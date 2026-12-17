import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    environment: str
    base_url: str
    username: str
    password: str
    manual_mfa_timeout_seconds: int
    disable_webauthn: bool
    customer_name: str
    loan_number: str


def get_settings(environment: str = "uat") -> Settings:
    environment = environment.lower()

    url = os.getenv("UAT_URL") if environment == "uat" else os.getenv(f"{environment.upper()}_URL")
    if not url:
        raise RuntimeError(f"No application URL configured for environment '{environment}'")

    username = os.getenv("MS_USERNAME", "")
    password = os.getenv("MS_PASSWORD", "")
    timeout = int(os.getenv("MANUAL_MFA_TIMEOUT_SECONDS", "180"))
    disable_webauthn = os.getenv("DISABLE_WEBAUTHN", "true").lower() in {"1", "true", "yes", "on"}
    customer_name = os.getenv("CUSTOMER_NAME", "").strip()
    loan_number = os.getenv("LOAN_NUMBER", "").strip()

    return Settings(
        environment=environment,
        base_url=url,
        username=username,
        password=password,
        manual_mfa_timeout_seconds=timeout,
        disable_webauthn=disable_webauthn,
        customer_name=customer_name,
        loan_number=loan_number,
    )
