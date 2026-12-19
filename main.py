from base64 import b64encode
import json
import re
import aiohttp
import asyncio

_CLIENT_ASSET_REGEX = re.compile(r'assets/([a-z0-9.]+)\.js')
_BUILD_NUMBER_REGEX = re.compile(r'build_number:"(\d+)"')
FALLBACK_BUILD_NUMBER = 9999
FALLBACK_BROWSER_VERSION = '125.0.0.0'

_cached_headers = None


async def _get_build_number(session, proxy=None, proxy_auth=None):
    async with session.get('https://discord.com/login', proxy=proxy, proxy_auth=proxy_auth) as resp:
        app = await resp.text()
        assets = _CLIENT_ASSET_REGEX.findall(app)
        if not assets:
            raise RuntimeError('Could not find client asset files')

    for asset in reversed(assets):
        async with session.get(f'https://discord.com/assets/{asset}.js', proxy=proxy, proxy_auth=proxy_auth) as resp:
            build = await resp.text()
            match = _BUILD_NUMBER_REGEX.search(build)
            if match:
                return int(match.group(1))

    raise RuntimeError('Could not find client build number')


async def _get_browser_version(session, proxy=None, proxy_auth=None):
    async with session.get(
        'https://versionhistory.googleapis.com/v1/chrome/platforms/win/channels/stable/versions',
        proxy=proxy,
        proxy_auth=proxy_auth,
    ) as response:
        data = await response.json()
        major = data['versions'][0]['version'].split('.')[0]
        return f'{major}.0.0.0'


def _get_user_agent(version):
    return (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
        f'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{version} Safari/537.36'
    )


async def _get_info(session, proxy=None, proxy_auth=None):
    try:
        async with session.post(
            'https://cordapi.dolfi.es/api/v2/properties/web',
            timeout=aiohttp.ClientTimeout(total=5),
            proxy=proxy,
            proxy_auth=proxy_auth,
        ) as resp:
            data = await resp.json()
            return data['properties'], data['encoded']
    except Exception:
        print('Info API temporarily down. Falling back to manual retrieval...')

    try:
        bn = await _get_build_number(session, proxy, proxy_auth)
    except Exception:
        print('Could not retrieve client build number. Falling back to hardcoded value...')
        bn = FALLBACK_BUILD_NUMBER

    try:
        bv = await _get_browser_version(session, proxy, proxy_auth)
    except Exception:
        print('Could not retrieve browser version. Falling back to hardcoded value...')
        bv = FALLBACK_BROWSER_VERSION

    properties = {
        'os': 'Windows',
        'browser': 'Chrome',
        'device': '',
        'browser_user_agent': _get_user_agent(bv),
        'browser_version': bv,
        'os_version': '10',
        'referrer': '',
        'referring_domain': '',
        'referrer_current': '',
        'referring_domain_current': '',
        'release_channel': 'stable',
        'system_locale': 'en-US',
        'client_build_number': bn,
        'client_event_source': None,
        'design_id': 0,
    }
    encoded = b64encode(json.dumps(properties, separators=(',', ':')).encode()).decode()
    return properties, encoded


async def get_final_headers(session=None, proxy=None, proxy_auth=None, token=None, refresh=False):
    global _cached_headers

    if _cached_headers is None or refresh:
        if session is None:
            async with aiohttp.ClientSession() as temp_session:
                properties, encoded = await _get_info(temp_session, proxy, proxy_auth)
        else:
            properties, encoded = await _get_info(session, proxy, proxy_auth)

        locale = properties.get('system_locale') or 'en-US'
        user_agent = properties.get('browser_user_agent') or _get_user_agent(FALLBACK_BROWSER_VERSION)

        _cached_headers = {
            'Accept': '*/*',
            'Accept-Language': locale,
            'Cache-Control': 'no-cache',
            'Origin': 'https://discord.com',
            'Pragma': 'no-cache',
            'Referer': 'https://discord.com/channels/@me',
            'User-Agent': user_agent,
            'X-Discord-Locale': locale,
            'X-Super-Properties': encoded,
        }

    headers = _cached_headers.copy()
    if token:
        headers['Authorization'] = token
    return headers


async def main():
    async with aiohttp.ClientSession() as session:
        headers = await get_final_headers(session)
        print(headers)
        print("\n\n\n\n\n")

        mail = str(input("Please enter your email address (associated with your account):\n")).strip()
        if "@" not in mail:
            return print("seems like wrong email address was provided, try again.")

        """
        {login: "t000@gmail.com"}
        """

        async with session.post('https://discord.com/api/v9/auth/forgot', headers=headers, json={
            'login': mail
        }) as resp:
            print(resp.status)
            resp_json = await resp.json()
            if resp.status == 200:
                method = resp_json.get("method", None)
                if method and method == "one_time_login":
                    print("Check your mail, an password reset link should show up.")
                    print("Please press and hold the `Login to Discord` button and select `Copy Url`")

        quick_login_url = str(input("Please enter your quick login url:\n")).strip()

        if quick_login_url and "https://discord.com/login/one-time?token=" in quick_login_url:
            async with session.post('https://discord.com/api/v9/auth/one-time-login', headers=headers, json={
                'ticket': quick_login_url.replace("https://discord.com/login/one-time?token=", "")
            }) as resp:
                print(resp.status)
                resp_json = await resp.json()
                if resp.status == 200:
                    print(f"Token is: {resp_json.get('token', 'not-found')}")
                


asyncio.run(main())