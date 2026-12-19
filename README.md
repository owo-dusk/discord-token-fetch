# discord-token-fetch
A helper repo to help fetch token with discord.py-self v2.1.0 headers

> NOTE: This repo is intended to be used with https://github.com/dolfies/discord.py-self/tree/20ae80b398ec83fa272f0a96812140e14868c88f version of Discord.py-self.

Recently discord tightned their Anti-abuse and invalidates token from server side if headers doesnt match. This invalidates token with `WebSocket closed with 4004` error.

Related issues:
1) https://github.com/dolfies/discord.py-self/issues/954
2) https://github.com/dolfies/discord.py-self/issues/952

 The solution to this issue would be to get token with suitable headers or to modify headers manually with matching ones based on the application/browser from where the token was fetched.

This repo makes use of `one time login` url discord sends via email to login without password and retrieve token

**How this works:**

1) Prompts user for email associated with their account
2) Sends a POST request to `/auth/forgot` with the payout `login` set to the email.
3) User then opens their mail, copies the url from `Login to Discord` button, pastes it when prompted
4) The code then posts a request to [/auth/one-time-login](https://docs.discord.food/authentication#one-time-login) with payload `ticket` with value from `token` field from the url.
5) This POST request then returns token value, which is provided to the user. Using this token should enable them to use Discord.py-self (version mentioned in this readme, I am not sure about latest version).

> NOTE: DO NOT USE THIS MULTIPLE TIMES IN A SHORT SPAN OF TIME!. Using this multiple times in a short time period may cause discord to disable account temporarily and require a password reset. Other than that its completely fine to use!