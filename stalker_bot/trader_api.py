"""Persistent trader registry and HTTP interface."""
from __future__ import annotations

import asyncio
import copy
import hmac
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import tempfile

from aiohttp import web

DEFAULTS = {
    'beans': 12, 'beer': 12, 'bread': 12, 'breadold': 5, 'chili': 6,
    'chocolate': 8, 'chocolate_p': 6, 'conserva': 10, 'corn': 8,
    'drink_crow': 8, 'energy_drink': 10, 'kolbasa': 8, 'mineral_water': 12,
    'mre': 5, 'nj_mre_snack1': 4, 'nj_mre_mc3': 4, 'nj_mre_mc1': 4,
    'nj_mre_mc2': 4, 'nj_mre_snack2': 4, 'nuts': 8, 'protein': 6,
    'raisins': 8, 'ration_ru': 4, 'ration_ukr': 4, 'salmon': 6,
    'sausage': 8, 'tea': 8, 'tomato': 6, 'tushonka': 10, 'vodka': 10,
    'vodka_quality': 4, 'vodka2': 6, 'water_drink': 12, 'medkit': 6,
    'bandage': 12, 'tourniquet': 6,
}
DEFAULT_PATH = Path(__file__).resolve().parents[1] / 'data' / 'trader_stocks.json'


def timestamp():
    return datetime.now(timezone.utc).isoformat()


class TraderStore:
    """Serialize writes in this process and replace the file atomically."""
    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path)
        self.lock = asyncio.Lock()
        if self.path.exists():
            self.state = json.loads(self.path.read_text(encoding='utf-8'))
        else:
            self.state = {'traders': {'barkeep': {'defaults': dict(DEFAULTS), 'stock': dict(DEFAULTS)}},
                          'revision': 0, 'updated_at': timestamp()}
            self._save(self.state)

    def _save(self, state):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        name = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.path.parent,
                                             prefix='.trader-', suffix='.tmp', delete=False) as file:
                name = file.name
                json.dump(state, file, indent=2, ensure_ascii=False, allow_nan=False)
                file.write('\n')
                file.flush()
                os.fsync(file.fileno())
            os.replace(name, self.path)
        finally:
            if name and os.path.exists(name):
                os.unlink(name)

    async def update(self, payload):
        if not isinstance(payload, dict) or set(payload) - {'traders', 'revision', 'updated_at'}:
            raise ValueError('Expected traders and optional revision and updated_at')
        traders = payload.get('traders')
        if not isinstance(traders, dict) or not traders:
            raise ValueError('traders must be a non-empty object')
        revision = payload.get('revision')
        if revision is not None and (type(revision) is not int or revision < 0):
            raise ValueError('revision must be a non-negative integer')
        for trader_id, record in traders.items():
            if not isinstance(trader_id, str) or not trader_id or not isinstance(record, dict) or not record:
                raise ValueError('Each trader must be a non-empty object')
            for field in ('defaults', 'stock'):
                if field not in record:
                    continue
                counts = record[field]
                if not isinstance(counts, dict) or any(not isinstance(k, str) or not k or type(v) is not int or v < 0 for k, v in counts.items()):
                    raise ValueError('Stock counts must be non-negative integers')
            # Reject non-JSON metadata before touching the persisted state.
            json.dumps(record, allow_nan=False)
        async with self.lock:
            if revision is not None and revision != self.state['revision']:
                raise web.HTTPConflict(text='Revision conflict; reload and retry')
            state = copy.deepcopy(self.state)
            for trader_id, record in traders.items():
                if trader_id not in state['traders']:
                    state['traders'][trader_id] = {'defaults': {}, 'stock': {}}
                current = state['traders'][trader_id]
                # Defaults are a complete setup; stock is a partial update.
                if 'defaults' in record:
                    current['defaults'] = copy.deepcopy(record['defaults'])
                    for item_id, count in record['defaults'].items():
                        current['stock'].setdefault(item_id, count)
                if 'stock' in record:
                    current['stock'].update(record['stock'])
                for field, value in record.items():
                    if field not in ('defaults', 'stock'):
                        current[field] = copy.deepcopy(value)
            state['revision'] += 1
            state['updated_at'] = timestamp()
            self._save(state)
            self.state = state
            return copy.deepcopy(state)


@web.middleware
async def cors(request, handler):
    try:
        response = await handler(request)
    except web.HTTPException as exc:
        add_cors(exc)
        raise
    add_cors(response)
    return response


def add_cors(response):
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Access-Control-Allow-Origin'] = '*'
    response.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type, X-GM-Key'


def create_app(store, gm_key=None):
    app = web.Application(middlewares=[cors], client_max_size=1024 * 1024)

    async def get_traders(request):
        return web.json_response(store.state)

    async def post_traders(request):
        if gm_key and not hmac.compare_digest(request.headers.get('X-GM-Key', '').encode(), gm_key.encode()):
            raise web.HTTPUnauthorized(text='Unauthorized')
        try:
            payload = await request.json()
            state = await store.update(payload)
        except (ValueError, json.JSONDecodeError) as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc
        return web.json_response(state)

    async def options(request):
        return web.Response(status=204)

    app.router.add_get('/api/traders', get_traders)
    app.router.add_post('/api/traders', post_traders)
    app.router.add_options('/api/traders', options)
    return app
