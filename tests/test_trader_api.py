import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.test_utils import TestClient, TestServer
from bot import StalkerBot
from stalker_bot.trader_api import DEFAULTS, TraderStore, create_app


class TraderAPITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / 'nested' / 'stocks.json'
        self.store = TraderStore(self.path)
        self.client = TestClient(TestServer(create_app(self.store, 'secret')))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        self.directory.cleanup()

    async def test_seed_and_get(self):
        response = await self.client.get('/api/traders', headers={'Origin': 'https://example.github.io'})
        self.assertEqual(response.status, 200)
        self.assertEqual(response.headers['Access-Control-Allow-Origin'], '*')
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        state = await response.json()
        self.assertEqual(state['traders']['barkeep'], {'defaults': DEFAULTS, 'stock': DEFAULTS})
        self.assertEqual(state['revision'], 0)
        self.assertEqual(TraderStore(self.path).state, state)

    async def test_startup_port_precedence(self):
        for environment, port in (({}, 15160), ({'PORT': '1234'}, 1234),
                                  ({'PORT': '1234', 'TRADER_API_PORT': '5678'}, 5678)):
            with self.subTest(environment=environment), patch.dict('os.environ', environment, clear=True), \
                    patch('stalker_bot.trader_api.TraderStore', return_value=self.store), \
                    patch('bot.web.AppRunner') as runner_class, patch('bot.web.TCPSite') as site_class:
                runner = runner_class.return_value
                runner.setup = AsyncMock()
                site_class.return_value.start = AsyncMock()
                bot = MagicMock()
                await StalkerBot.start_trader_api(bot)
                site_class.assert_called_once_with(runner, '0.0.0.0', port)
                site_class.return_value.start.assert_awaited_once()

    async def test_auth_cors_and_persistence(self):
        payload = {'traders': {'barkeep': {'stock': {'beans': 3}}}, 'revision': 0}
        for key in (None, 'wrong'):
            response = await self.client.post('/api/traders', json=payload, headers={'X-GM-Key': key} if key else {})
            self.assertEqual(response.status, 401)
            self.assertEqual(response.headers['Access-Control-Allow-Origin'], '*')
        response = await self.client.options('/api/traders', headers={'Origin': 'https://example.github.io', 'Access-Control-Request-Method': 'POST', 'Access-Control-Request-Headers': 'content-type,x-gm-key'})
        self.assertEqual(response.status, 204)
        self.assertIn('X-GM-Key', response.headers['Access-Control-Allow-Headers'])
        response = await self.client.post('/api/traders', json=payload, headers={'X-GM-Key': 'secret'})
        self.assertEqual(response.status, 200)
        state = await response.json()
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(state['traders']['barkeep']['stock']['beans'], 3)
        self.assertEqual(state['revision'], 1)
        self.assertEqual(TraderStore(self.path).state, state)
        response = await self.client.post('/api/traders', json=payload, headers={'X-GM-Key': 'secret'})
        self.assertEqual(response.status, 409)
        self.assertEqual(TraderStore(self.path).state, state)

    async def test_validation_and_new_trader(self):
        response = await self.client.post('/api/traders', json={'traders': {'barkeep': {'stock': {'beans': -1}}}}, headers={'X-GM-Key': 'secret'})
        self.assertEqual(response.status, 400)
        response = await self.client.post('/api/traders', json={'traders': {'character-beard': {'defaults': {'bread': 5}}}}, headers={'X-GM-Key': 'secret'})
        self.assertEqual((await response.json())['traders']['character-beard']['stock'], {'bread': 5})

    async def test_open_writes_when_key_unset(self):
        client = TestClient(TestServer(create_app(self.store)))
        await client.start_server()
        try:
            response = await client.post('/api/traders', json={'traders': {'barkeep': {'stock': {'beans': 2}}}})
            self.assertEqual(response.status, 200)
        finally:
            await client.close()

    async def test_get_response_can_be_posted_back(self):
        response = await self.client.get('/api/traders')
        payload = await response.json()
        payload['traders']['barkeep']['stock']['beans'] = 7
        response = await self.client.post('/api/traders', json=payload, headers={'X-GM-Key': 'secret'})
        self.assertEqual(response.status, 200)
        state = await response.json()
        self.assertEqual(state['traders']['barkeep']['stock']['beans'], 7)
        self.assertEqual(state['revision'], 1)
        self.assertEqual(TraderStore(self.path).state, state)
