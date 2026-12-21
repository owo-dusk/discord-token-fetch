# discord-token-fetch
A helper repo to help fetch token with discord.py-self v2.1.0 headers

> NOTE: This repo is intended to be used with https://github.com/dolfies/discord.py-self/tree/20ae80b398ec83fa272f0a96812140e14868c88f version of Discord.py-self.

Recently discord tightned their Anti-abuse and invalidates token from server side if headers doesnt match. This invalidates token with `WebSocket closed with 4004` error.

Related issues:
1) https://github.com/dolfies/discord.py-self/issues/954
2) https://github.com/dolfies/discord.py-self/issues/952

 The solution to this issue would be to get token with suitable headers or to modify headers manually with matching ones based on the application/browser from where the token was fetched.

This repo makes use of QR code login option for Desktop devices that Discord provides

**How this works (simple):**

1) The code displays a QR code
2) User scans the QR Code with their mobile app from `settings` -> `QR Code` option
3) The code then returns Token of the account using suitable headers for discord.py-self

**How to use it:**

**Mobile:**
```
cd && cd storage/downloads && git clone https://github.com/owo-dusk/discord-token-fetch && cd discord-token-fetch && pkg install python-cryptography -y && pip install qrcode rich && python main.py
```

**Desktop**
```
git clone https://github.com/owo-dusk/discord-token-fetch
pip install -r requirements.txt
python main.py
```

A QR Code will be displayed, please scan it with your mobile device. Once done, a token will be displayed!

**How this works (technical part)**

Basically: We implemented https://docs.discord.food/remote-authentication/desktop
This code acts as a Desktop client for remote authentication.

This is a much safer alternative to `one time code` method implemented at `old_onetime.py`