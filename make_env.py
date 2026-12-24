import secrets
from pathlib import Path

HERE = Path(__file__).parent


def main():
    target = HERE / ".env"
    if target.exists():
        print(".env already exists, so nothing was changed.")
        return
    lines = []
    for line in (HERE / ".env.example").read_text(encoding="utf-8").splitlines():
        if line.endswith("=change-me"):
            line = line.removesuffix("change-me") + secrets.token_urlsafe(15)
        lines.append(line)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Made .env with new random passwords. Open it to see the admin and public sign-in.")


if __name__ == "__main__":
    main()
