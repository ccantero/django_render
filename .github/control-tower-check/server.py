import os
from datetime import timedelta
from itertools import count

os.environ.update(
    DJANGO_SETTINGS_MODULE="django_render.settings",
    DJANGO_SKIP_ENV_FILE="1",
    CC_DEBUG="True",
    SECRET_KEY="mobile-fixture",
    TUTORIAL_BOT_TOKEN="fixture",
    TELEGRAM_WEBHOOK_TOKEN="fixture",
    DATABASE_URL="sqlite:///" + os.environ["RUNNER_TEMP"] + "/tower-mobile-fixture.sqlite3",
    V2_PORTFOLIO_DATABASE_URL="",
    V2_JOURNAL_DATABASE_URL="",
)
import django

django.setup()

from django.contrib.auth import get_user_model
from django.core.management import call_command
from core import control_tower, trader, trader_portfolio
from core.test_control_tower import sample

call_command("migrate", interactive=False, run_syncdb=True, verbosity=0)
for email, is_staff in [("mobile-staff@example.test", True), ("mobile-user@example.test", False)]:
    get_user_model().objects.create_user(email, "local-browser-fixture", is_staff=is_staff)

cycles = count(4)


def collect_fixture():
    evidence = sample.__wrapped__()
    now = evidence["now"]
    evidence["credentials"] = "disabled"
    evidence["producer"]["cycles"]["BUY"]["number"] = next(cycles)
    evidence["worker"]["requests"].update(
        internal_buy={"success": (now - timedelta(hours=2)).isoformat()},
        external_sell={"issue": "unresolved"},
    )
    return control_tower.evaluate(**evidence)


control_tower.collect = collect_fixture
trader_portfolio.read = lambda: {}
trader.bounded = lambda *args: None
trader.target = lambda: ("00000000-0000-0000-0000-000000000001", "mobile-fixture")
call_command("runserver", "127.0.0.1:7310", use_reloader=False)
