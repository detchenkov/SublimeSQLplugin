"""Profiles contain no credentials or arbitrary ODBC attributes."""
import re

DRIVERS = ("ODBC Driver 17 for SQL Server", "ODBC Driver 18 for SQL Server")
AUTH_LABELS = {"windows": "Windows", "sql": "SQL Server", "azure_mfa": "Microsoft Entra ID (MFA)"}
FIELDS = {"id", "environment", "server", "database", "authentication", "driver"}
ENVIRONMENTS = ("dev", "development", "test", "qa", "staging", "local")


def validate_profile(profile: dict) -> dict:
    if not isinstance(profile, dict):
        raise ValueError("Select a connection profile.")
    profile = profile.copy()
    trust = profile.pop("trust_server_certificate", False)
    if type(trust) is not bool:
        raise ValueError("trust_server_certificate must be true or false.")
    fields = FIELDS
    if isinstance(profile.get("authentication"), str) and profile["authentication"].strip() == "azure_mfa":
        if trust:
            raise ValueError("Microsoft Entra ID requires TLS certificate verification.")
        if "username" in profile:
            fields = FIELDS | {"username"}
    if profile.keys() != fields:
        raise ValueError("Check the required connection fields and remove unsupported settings.")
    if any(not isinstance(v, str) or not v.strip() or len(v) > 256 or not v.isprintable()
           for v in profile.values()):
        raise ValueError("Profile values must be nonempty printable text up to 256 characters.")
    result = {k: v.strip() for k, v in profile.items()}
    result["environment"] = result["environment"].lower()
    if result["environment"] not in ENVIRONMENTS:
        raise ValueError("Only non-production development and test environments are allowed.")
    if not re.fullmatch(r"[\w .-]{1,64}", result["id"]):
        raise ValueError("Use 1 to 64 letters, numbers, spaces, underscores, dots or hyphens for the profile name.")
    if result["authentication"] not in AUTH_LABELS or result["driver"] not in DRIVERS:
        raise ValueError("Use authentication 'windows', 'sql' or 'azure_mfa' with Microsoft ODBC Driver 17 or 18.")
    if result["authentication"] == "azure_mfa" and result["driver"] == DRIVERS[0] and "username" not in result:
        raise ValueError("Enter an Entra sign-in name for Driver 17 or choose Driver 18.")
    if trust:
        result["trust_server_certificate"] = True
    return result


def choices(settings):
    profiles = []
    if settings.get("enable_live") is True:
        configured = settings.get("profiles", [])
        if not isinstance(configured, list):
            raise ValueError("Profiles must be a list.")
        profiles.extend(validate_profile(p) for p in configured)
        if len({p["id"].casefold() for p in profiles}) != len(profiles):
            raise ValueError("Profile names must be unique.")
    return profiles


def change_profiles(saved, original, replacement):
    """Apply one validated edit to the latest settings without overwriting unrelated edits."""
    profiles = choices(dict(enable_live=True, profiles=saved))
    result = saved.copy()
    if original is not None:
        if original not in profiles:
            raise ValueError("This connection changed. Reopen Manage Connections.")
        index = profiles.index(original)
        result.pop(index)
    else:
        index = len(result)
    if replacement is not None:
        result.insert(index, validate_profile(replacement))
    choices(dict(enable_live=True, profiles=result))
    return result


def target_name(profile):
    return f"SublimeSqlServer/{profile['id']}/{profile['server']}"


def certificate_notice(profile):
    return " • TLS certificate not verified" if profile.get("trust_server_certificate") is True else ""


def label(profile):
    return (f"{profile['environment'].upper()} • {profile['id']} • "
            f"{profile['server']} / {profile['database']}{certificate_notice(profile)}")
