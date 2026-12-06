"""Persistent trader registry and HTTP interface."""
from __future__ import annotations

import asyncio
import copy
import hmac
import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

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
logger = logging.getLogger(__name__)


def timestamp():
    return datetime.now(timezone.utc).isoformat()


class RevisionConflict(Exception):
    """The supplied revision no longer matches the stored revision."""


def validate_update(payload):
    if not isinstance(payload, dict) or set(payload) - {'traders', 'revision', 'updated_at'}:
        raise ValueError('Expected traders and optional revision and updated_at')
    traders = payload.get('traders')
    if not isinstance(traders, dict) or not traders:
        raise ValueError('traders must be a non-empty object')
    revision = payload.get('revision')
    if 'revision' in payload and (type(revision) is not int or revision < 0):
        raise ValueError('revision must be a non-negative integer')
    for trader_id, record in traders.items():
        if not isinstance(trader_id, str) or not trader_id.strip():
            raise ValueError('Trader IDs must be non-blank strings')
        if not isinstance(record, dict) or not record:
            raise ValueError(f'Trader {trader_id!r} must be a non-empty object')
        for field in ('defaults', 'stock'):
            counts = record.get(field, {})
            if not isinstance(counts, dict):
                raise ValueError(f'{field} for trader {trader_id!r} must be an object')
            for item_id, count in counts.items():
                if not isinstance(item_id, str) or not item_id.strip():
                    raise ValueError(f'Item IDs in {field} for trader {trader_id!r} must be non-blank strings')
                if type(count) is not int or count < 0:
                    raise ValueError(f'{field} count for item {item_id!r} in trader {trader_id!r} must be a non-negative integer')
    return traders, revision


def merge_trader(current, patch):
    # Replacing defaults defines the setup. Stock updates are partial.
    defaults = patch.get('defaults', current.get('defaults', {}))
    stock = {**defaults, **current.get('stock', {}), **patch.get('stock', {})}
    return {**current, **patch, 'defaults': defaults, 'stock': stock}


class TraderStore:
    """Keep the last committed snapshot available while a worker saves updates."""

    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path)
        self._write_lock = Lock()
        try:
            self._state = json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            self._state = {
                'traders': {'barkeep': {'defaults': dict(DEFAULTS), 'stock': dict(DEFAULTS)}},
                'revision': 0,
                'updated_at': timestamp(),
            }
            self._save(self._state)

    @property
    def state(self):
        return copy.deepcopy(self._state)

    def _save(self, state):
        try:
            data = (json.dumps(state, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode('utf-8')
        except (ValueError, RecursionError) as exc:
            raise ValueError('Trader payload must contain valid UTF-8 JSON values') from exc

        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='wb', dir=self.path.parent,
                                             prefix='.trader-', suffix='.tmp', delete=False) as file:
                temporary = Path(file.name)
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, self.path)
            temporary = None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    async def update(self, payload):
        try:
            return await asyncio.to_thread(self._commit, payload)
        except RecursionError as exc:
            raise ValueError('Trader payload is nested too deeply') from exc

    def _commit(self, payload):
        traders, revision = validate_update(payload)
        # Keep the complete transaction in the worker, even if the request ends.
        with self._write_lock:
            current = self._state
            current_revision = current['revision']
            if revision is not None and revision != current_revision:
                raise RevisionConflict(f'Revision conflict: expected {current_revision}, received {revision}. Reload and retry.')

            updated = dict(current['traders'])
            for trader_id, patch in traders.items():
                updated[trader_id] = merge_trader(updated.get(trader_id, {}), copy.deepcopy(patch))
            state = {**current, 'traders': updated, 'revision': current_revision + 1, 'updated_at': timestamp()}
            result = copy.deepcopy(state)
            self._save(state)
            self._state = state
            return result


@web.middleware
async def cors(request, handler):
    try:
        response = await handler(request)
    except web.HTTPException as exc:
        headers = exc.headers.copy()
        headers.pop('Content-Type', None)
        headers.pop('Content-Length', None)
        response = web.json_response({'error': exc.text}, status=exc.status, headers=headers)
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
        except (ValueError, RecursionError) as exc:
            raise web.HTTPBadRequest(text='Request body must be valid JSON') from exc
        try:
            state = await store.update(payload)
        except RevisionConflict as exc:
            raise web.HTTPConflict(text=str(exc)) from exc
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from exc
        except OSError as exc:
            logger.exception('Could not save trader state')
            raise web.HTTPInternalServerError(text='Could not save trader state. Retry the request.') from exc
        return web.json_response(state)

    async def options(request):
        return web.Response(status=204)

    app.router.add_get('/api/traders', get_traders)
    app.router.add_post('/api/traders', post_traders)
    app.router.add_options('/api/traders', options)
    return app
