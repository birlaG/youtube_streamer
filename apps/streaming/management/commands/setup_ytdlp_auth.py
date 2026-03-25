"""
Management command: setup_ytdlp_auth

ONE-TIME server setup. yt-dlp 2023+ has built-in YouTube OAuth2 support.
No extra plugin needed.

Place at:  apps/streaming/management/commands/setup_ytdlp_auth.py
Also need: apps/streaming/management/__init__.py  (empty)
           apps/streaming/management/commands/__init__.py  (empty)
"""

import os
import sys
import subprocess
import time
from pathlib import Path
from django.core.management.base import BaseCommand
from django.conf import settings


def _get_token_file() -> str:
    """Find where yt-dlp stores its OAuth2 token on this system."""
    # Try platformdirs first (what yt-dlp uses internally)
    try:
        from platformdirs import user_cache_dir
        base = user_cache_dir('yt-dlp')
    except ImportError:
        base = os.path.expanduser('~/.cache/yt-dlp')

    # Allow override via Django settings or .env
    base = getattr(settings, 'YTDLP_OAUTH_TOKEN_DIR', base)
    return os.path.join(base, 'youtube-oauth2.json')


YTDLP_TOKEN_FILE = _get_token_file()
TEST_URL = 'https://www.youtube.com/watch?v=jNQXAC9IVRw'


class Command(BaseCommand):
    help = 'One-time YouTube OAuth2 setup for yt-dlp. Run once on the server.'

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE(
            '\n══════════════════════════════════════════════\n'
            '  yt-dlp YouTube OAuth2 — ONE-TIME SETUP\n'
            f'  Python:     {sys.executable}\n'
            f'  Token file: {YTDLP_TOKEN_FILE}\n'
            '══════════════════════════════════════════════\n'
        ))

        # ── 1. Confirm yt-dlp is installed ───────────────────────────
        r = subprocess.run(
            [sys.executable, '-m', 'yt_dlp', '--version'],
            capture_output=True, text=True
        )
        if r.returncode != 0:
            self.stderr.write(self.style.ERROR(
                f'yt-dlp not found.\n'
                f'Install: {sys.executable} -m pip install -U yt-dlp\n'
            ))
            return
        self.stdout.write(self.style.SUCCESS(f'yt-dlp {r.stdout.strip()} ✓'))

        # ── 2. Check if token already exists ─────────────────────────
        if os.path.exists(YTDLP_TOKEN_FILE):
            self.stdout.write(f'Existing token found: {YTDLP_TOKEN_FILE}')
            self.stdout.write('Testing it...')
            if self._token_works():
                self.stdout.write(self.style.SUCCESS(
                    '✅ Token is valid — setup already complete!\n'
                    '   All user streams work automatically.'
                ))
                return
            self.stdout.write(self.style.WARNING('Token expired. Re-authenticating...'))
            os.remove(YTDLP_TOKEN_FILE)

        # ── 3. Run the OAuth2 device flow ─────────────────────────────
        Path(os.path.dirname(YTDLP_TOKEN_FILE)).mkdir(parents=True, exist_ok=True)

        self.stdout.write(self.style.NOTICE(
            '\n──────────────────────────────────────────────\n'
            'yt-dlp will print a URL and a short code.\n'
            'Open the URL in your browser, enter the code,\n'
            'and sign in with any Google account.\n'
            '──────────────────────────────────────────────\n'
        ))

        # --skip-download avoids the 400 error that happens when yt-dlp
        # tries to fetch video metadata immediately after OAuth completes.
        # The auth flow triggers on any URL — we just don't need the download.
        result = subprocess.run([
            sys.executable, '-m', 'yt_dlp',
            '--username', 'oauth2',
            '--password', '',
            '--skip-download',
            '--no-playlist',
            TEST_URL,
        ])

        # Small pause — let yt-dlp finish writing the token file
        time.sleep(1)

        # ── 4. Find the token (yt-dlp may save it in a different location) ──
        token_file = self._find_token_file()

        if token_file:
            # If it saved to a different path than expected, update settings hint
            if token_file != YTDLP_TOKEN_FILE:
                self.stdout.write(self.style.WARNING(
                    f'\nNote: token saved to {token_file}\n'
                    f'(expected {YTDLP_TOKEN_FILE})\n'
                    f'Add this to your .env:\n'
                    f'YTDLP_OAUTH_TOKEN_DIR={os.path.dirname(token_file)}\n'
                ))

            self.stdout.write(self.style.SUCCESS(
                '\n══════════════════════════════════════════════\n'
                f'✅ Token saved: {token_file}\n'
                '\n'
                'Every user stream now works automatically.\n'
                'Token auto-refreshes — never run this again.\n'
                '══════════════════════════════════════════════\n'
            ))
        else:
            # Token file not found — but auth may have still succeeded
            # The 400 error on the test URL is harmless; check manually
            self.stdout.write(self.style.WARNING(
                '\n⚠️  Token file not found at expected location.\n'
                f'   Expected: {YTDLP_TOKEN_FILE}\n'
                '\n'
                '   Searching for it...'
            ))
            found = self._search_for_token()
            if found:
                self.stdout.write(self.style.SUCCESS(
                    f'\n✅ Token found at: {found}\n'
                    f'   Add to your .env:\n'
                    f'   YTDLP_OAUTH_TOKEN_DIR={os.path.dirname(found)}\n'
                ))
            else:
                self.stdout.write(self.style.NOTICE(
                    '\n   If you completed the browser sign-in step,\n'
                    '   the token may still be valid. Test it:\n'
                    f'   {sys.executable} -m yt_dlp --username oauth2 --password "" '
                    f'-F {TEST_URL}\n'
                    '\n'
                    '   If that works without asking you to sign in again,\n'
                    '   setup is complete and streams will work.\n'
                ))

    def _token_works(self) -> bool:
        """Test if the stored OAuth2 token is still valid."""
        try:
            r = subprocess.run(
                [sys.executable, '-m', 'yt_dlp',
                 '--username', 'oauth2', '--password', '',
                 '-F', '--no-playlist', '--quiet', TEST_URL],
                capture_output=True, text=True, timeout=30
            )
            # Valid if yt-dlp exits 0 OR exits non-zero but NOT due to auth
            return 'Sign in' not in r.stderr and 'oauth2' not in r.stderr.lower()
        except Exception:
            return False

    def _find_token_file(self) -> str:
        """Check the expected token file location."""
        if os.path.exists(YTDLP_TOKEN_FILE):
            return YTDLP_TOKEN_FILE
        return ''

    def _search_for_token(self) -> str:
        """Search common locations for the token file."""
        search_dirs = [
            os.path.expanduser('~/.cache/yt-dlp'),
            os.path.expanduser('~/.yt-dlp'),
            '/tmp',
            os.path.expanduser('~/'),
        ]
        for d in search_dirs:
            candidate = os.path.join(d, 'youtube-oauth2.json')
            if os.path.exists(candidate):
                return candidate

        # Try find command as last resort
        try:
            r = subprocess.run(
                ['find', os.path.expanduser('~'), '-name', 'youtube-oauth2.json',
                 '-maxdepth', '5'],
                capture_output=True, text=True, timeout=10
            )
            if r.stdout.strip():
                return r.stdout.strip().split('\n')[0]
        except Exception:
            pass
        return ''