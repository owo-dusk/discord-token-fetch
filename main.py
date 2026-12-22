import asyncio
import base64
import hashlib
import random

import aiohttp
import qrcode
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from rich.console import Console

from headers import get_headers

console = Console()


class CloseEvents:
    NormalClosure = 1000
    InvalidVersion = 4000
    DecodeError = 4001
    HandshakeFailure = 4002
    Timeout = 4003

    def get_explanation(event: int) -> str:
        explanations = {
            1000 : "The remote auth session was finished or canceled successfully.",
            4000 : "You sent an invalid version for the remote auth Gateway.",
            4001 : "You sent an invalid payload. Don't do that!",
            4002: "The initial handshake failed. Maybe reconnect and try again?",
            4003: "Your session timed out. Reconnect and start a new one."
        }

        return explanations.get(event, "No explanation available.")

class Opcodes:
    # Initial `hello` from the websocket. Defines the heartbeat and timeout intervals
    Hello = "hello"
    # Acknowledges a received client heartbeat
    Heartbeat = "heartbeat_ack" # no other fields
    # Requests a cryptographic proof of the handshake
    NonceProof = "nonce_proof"
    # Acknowledges a successful handshake
    PendingRemoteInit = "pending_remote_init"
    # Acknowledges a successful mobile session creation
    PendingTicket = "pending_ticket"
    # Indicates that the mobile session was finished
    PendingLogin = "pending_login"
    # Indicates that the mobile session was canceled
    Cancel = "cancel" # no other fields

class HelloEvent:
    def __init__(self, data: dict):
        # This is the time we have left to complete the authentication.
        # We have to start new websocket connection if passed this time.
        self.timeout: int = data.get("timeout_ms", 100000)
        # We need to ping websocket at this heart beat interval.
        self.heartbeat: int = data.get("heartbeat_interval", 40000)

class NonceProofEvent:
    def __init__(self, data: dict):
        # We have to decrypt this with our private key
        # We should then send an Opcode Nonce Proof payload containing the base64URL-encoded decrypted nonce.
        self.encrypted_nonce: str = data.get("encrypted_nonce", "")

class PendingRemoteInitEvent:
    def __init__(self, data: dict):
        self.fingerprint: str = data.get("fingerprint", "")
        
class PendingTicketEvent:
    def __init__(self, data: dict):
        self.encrypted_user_payload: str = data.get("encrypted_user_payload", "")

class PendingLoginEvent:
    def __init__(self, data:dict):
        self.ticket: str = data.get("ticket", "")


class AuthClient:
    def __init__(self):
        self.token = None
        self.headers = None
        self.ticket = None
        self.session = None
        # Time left in MS
        self.timeout = None
        self.qr_code_url = None

        self._private_key = None
        self._public_key = None

        self._ack_received = None # will be created in _connect

        self._API_VERSION = 2
        self._GATEWAY_URL = f"wss://remote-auth-gateway.discord.gg/?v={self._API_VERSION}"
        self._ORIGIN = "https://discord.com"
        self._LOGIN_URL = "https://discord.com/api/v9/users/@me/remote-auth/login"


    async def _update_headers(self):
        self.headers = await get_headers(session=self.session)

    def display_qr_code(self, url: str) -> bool:
        qr = qrcode.QRCode(border=2)
        qr.add_data(url)
        qr.make(fit=True)
        qr.print_ascii(invert=True)

        # Display URL for mobile users to open directly:

        console.print("[#b1a7cc][INFO] If you are on mobile, open url directly on browser. Discord app should automatically open up:[/]")
        console.print(f"[##da92e8]{url}[/]")
        return True

    def _generate_private_and_public_keys(self):
        """
        Generates a private and public key to be used 
        """
        self._private_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048,
        )
        # We pass this public key to discord.
        self._public_key = self._private_key.public_key()

    def get_fingerprint_url(self, fingerprint):
        """
        We use our encoded fingerprint as qr code. This can be done after pending remote init
        """
        return f"https://discord.com/ra/{fingerprint}"

    async def _login(self):
        """
        Logs into Discord with ticket
        """
        if not self.ticket:
            return

        async with self.session.post('https://discord.com/api/v9/users/@me/remote-auth/login', headers=self.headers, json={
            'ticket': self.ticket
        }) as resp:
            console.print(f"[#b1a7cc]{resp.status}[/]")
            if resp.status == 200:
                resp_json = await resp.json()
                token = None
                encrypted_token = resp_json.get("encrypted_token")
                if encrypted_token:
                    token = self._decrypt_token(encrypted_token)
                    console.print(f"[#7ee787][SUCCESS] Token is: {token}[/]")
            else:
                err_text = await resp.text()
                console.print(f"[#f0a060][WARN] Failed to get token ({resp.status}): {err_text}[/]")


    def _reset_keys(self):
        """
        Resets public and private keys
        """
        self._public_key, self._private_key = None, None

    def _get_spki_bytes(self) -> bytes:
        return self._public_key.public_bytes(
            encoding=serialization.Encoding.DER,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )

    def _get_encoded_public_key(self):
        spki = self._get_spki_bytes()
        encoded_public_key = base64.b64encode(spki).decode("utf-8")
        
        return encoded_public_key

    def _get_expected_fingerprint(self) -> str:
        digest = hashlib.sha256(self._get_spki_bytes()).digest()
        return base64.urlsafe_b64encode(digest).decode("utf-8").rstrip("=")


    def _decrypt_nonce_proof(self, encrypted_nonce):
        """
        Decrypts Nonce Proof request with our private key.
        We must then send a `nonce_proof` Sent with this nonce value
        """
        nonce = self._private_key.decrypt(
            base64.b64decode(encrypted_nonce),
            padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None),
        )
        nonce_proof = base64.urlsafe_b64encode(nonce).decode("utf-8").rstrip("=")

        return nonce_proof

    def _decrypt_token(self, encrypted_token):
        encrypted_token_bytes = base64.b64decode(encrypted_token)
        self.token = self._private_key.decrypt(
            encrypted_token_bytes,
            padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None),
        ).decode("utf-8")

        return self.token

    async def _heartbeat_loop(
        self, ws: aiohttp.ClientWebSocketResponse, interval_ms: int
    ):
        interval = interval_ms / 1000
        await asyncio.sleep(interval * random.random())

        while not ws.closed:
            self._ack_received.clear()
            await ws.send_json({"op": "heartbeat"})
            await asyncio.sleep(interval)

            if not ws.closed and not self._ack_received.is_set():
                # aiohttp expects bytes for `message=`
                await ws.close(code=1001, message=b"Heartbeat ACK timeout")
                return

    async def _connect(self):
        """
        Creates a Websocket connection with discord.
        """
        self._ack_received = asyncio.Event()

        heartbeat_task = None
        ws_headers = {"User-Agent": self.headers["User-Agent"]}
        async with self.session.ws_connect(self._GATEWAY_URL, origin=self._ORIGIN, headers=ws_headers) as ws:
            try:
                async for msg in ws:
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        data = msg.json()
                        op = data.get("op")

                        if op == Opcodes.Hello:
                            parsed = HelloEvent(data)
                            # Start heartbeat
                            heartbeat_task = asyncio.create_task(
                                self._heartbeat_loop(ws, parsed.heartbeat)
                            )
                            self.timeout = parsed.timeout

                            encoded_public_key = self._get_encoded_public_key()
                            # Initiate by sending our public key.
                            await ws.send_json(
                                {"op": "init", "encoded_public_key": encoded_public_key}
                            )

                        elif op == Opcodes.Heartbeat:
                            self._ack_received.set()

                        elif op == Opcodes.NonceProof:
                            """
                            We are requested to prove we have the private key.
                            """
                            parsed = NonceProofEvent(data)

                            nonce = self._decrypt_nonce_proof(parsed.encrypted_nonce)

                            # Once decrypted, we sent the nonce back.
                            await ws.send_json(
                                {"op": "nonce_proof", "nonce": nonce}
                            )

                        elif op == Opcodes.PendingRemoteInit:
                            parsed = PendingRemoteInitEvent(data)
                            fingerprint = parsed.fingerprint

                            if fingerprint != self._get_expected_fingerprint():
                                console.print("[#f0a060][WARN] Fingerprints did not match at Pending Remote Init. Closing connection.[/]")
                                await ws.close()
                                return

                            self.qr_code_url = self.get_fingerprint_url(fingerprint)
                            self.display_qr_code(self.qr_code_url)

                        elif op == Opcodes.PendingTicket:
                            # QR code scanned, waiting user approval
                            parsed = PendingTicketEvent(data)
                            payload = self._private_key.decrypt(
                                base64.b64decode(parsed.encrypted_user_payload),
                                padding.OAEP(
                                    mgf=padding.MGF1(algorithm=hashes.SHA256()),
                                    algorithm=hashes.SHA256(),
                                    label=None,
                                ),
                            ).decode("utf-8")
                            userid, _, _, username = payload.split(":", 3)

                            console.print(f"[#b1a7cc][INFO] Mobile QR scan detected for user {username} [{userid}][/]")


                        elif op == Opcodes.PendingLogin:
                            parsed = PendingLoginEvent(data)
                            self.ticket = parsed.ticket

                            # Attempt to login with the ticket
                            await self._login()
                            # Close after attempting
                            await ws.close(code=CloseEvents.NormalClosure)
                            return

                        elif op == Opcodes.Cancel:
                            console.print("[#f0a060][WARN] Login canceled on mobile.[/]")
                            return
                            
                    elif msg.type == aiohttp.WSMsgType.ERROR:
                        console.print(f"[#f2777a][ERROR] WebSocket error: {ws.exception()}[/]")
                        break

                """Handle Gateway clousure"""
                console.print(f"[#b1a7cc][INFO] Gateway closed with code: {ws.close_code}[/]")
                console.print(f"[#b1a7cc][INFO] Clousure reason: {CloseEvents.get_explanation(ws.close_code)}[/]")
            finally:
                if heartbeat_task:
                    heartbeat_task.cancel()
                    await asyncio.gather(heartbeat_task, return_exceptions=True)

                self._reset_keys()
        

    async def start(self):
        self.token = None
        self.ticket = None
        self.qr_code_url = None
        # Set private and public keys for this session
        self._generate_private_and_public_keys()
        # Create session and run
        async with aiohttp.ClientSession() as session:
            self.session = session
            try:
                # Update headers
                await self._update_headers()
                await self._connect()
            finally:
                self.session = None

        return self.token
    
async def main():
    client = AuthClient()
    token = await client.start()
    console.print(f"[#b1a7cc]Got token: {bool(token)}[/]")


if __name__ == "__main__":
    asyncio.run(main())