from typing import Any


def user_full_name(user: Any) -> str:
    profile = getattr(user, "profile", None)
    if profile is None:
        return ""
    return f"{profile.first_name} {profile.last_name}".strip()


def user_brief(user: Any) -> dict[str, Any] | None:
    if user is None:
        return None
    return {"id": user.id, "email": user.email, "full_name": user_full_name(user)}
