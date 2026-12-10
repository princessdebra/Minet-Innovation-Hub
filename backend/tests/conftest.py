"""Test isolation. Loaded by pytest before any test module imports the app.

Tests run against their own database and can never reach live services. Without this,
tests shared the development database with a running worker, which picked up
test-created generation jobs and started real (token-spending) OpenMAIC runs.

    One-time setup:  DB_NAME=innovation_hub_test python init_db.py
"""
import os

# load_dotenv() in app.config never overrides variables that are already set.
os.environ["DB_NAME"] = os.environ.get("TEST_DB_NAME", "innovation_hub_test")
os.environ["OPENMAIC_BASE_URL"] = ""            # integration tests point it at a local stub
os.environ["OPENMAIC_ACCESS_CODE"] = ""
os.environ["IP_FAILURE_LIMIT"] = "100000"    # the sign-in throttle has its own test; others must not trip it
os.environ["RATE_LIMIT_SESSION_PER_MINUTE"] = "0"     # the request limit has its own test
os.environ["RATE_LIMIT_ANONYMOUS_PER_MINUTE"] = "0"
os.environ["EMAIL_PROVIDER"] = "log"
os.environ["EMAIL_REDIRECT_TO"] = ""
os.environ["ENGAGEMENT_AI_BASE_URL"] = ""
os.environ["ENGAGEMENT_AI_API_KEY"] = ""
os.environ["ENGAGEMENT_TICK_SECONDS"] = "0"
os.environ["STORAGE_ROOT"] = os.path.join(os.path.dirname(__file__), "..", "var", "test-storage")
# Video: never touch fal.ai with a real key; tests that need fal mock the client.
os.environ["FAL_API_KEY"] = "test-key-never-used"
os.environ["FAL_VIDEO_ENABLED"] = "false"
os.environ["FAL_DAILY_SPEND_LIMIT_USD"] = "0"
os.environ["GEMINI_ENABLED"] = "false"
os.environ["SHUFFLE_QUIZ_OPTIONS"] = "false"
os.environ["SLIDE_PASSAGE_CHARS"] = "0"
os.environ["AI_NARRATION_EDIT"] = "false"     # the shuffle has its own tests
# Most tests drive a generation straight through to lessons; the review pause has its own test.
os.environ["AI_OUTPUT_REVIEW"] = "false"
os.environ["KOKORO_URL"] = ""          # tests mock the narration voice
# Review model and image generation: tests mock them; nothing real is ever called.
os.environ["REVIEW_AI_BASE_URL"] = ""
os.environ["GEMINI_IMAGE_API_KEY"] = "test-key-never-used"
os.environ["GEMINI_IMAGE_ENABLED"] = "false"
os.environ["GEMINI_IMAGE_DAILY_LIMIT"] = "0"


import pytest


@pytest.fixture(scope="session", autouse=True)
def restore_admin_at_end():
    yield
    from helpers import reset_admin   # imported late: the app must see the test environment first
    reset_admin()
