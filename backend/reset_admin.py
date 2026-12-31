"""Reset one V2 account locally. A new Argon2id hash invalidates its sessions."""
from backend.provision_admin import main


if __name__ == "__main__":
    main(reset=True)
