import base64
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.core.management.base import BaseCommand, CommandError
from py_vapid import Vapid


class Command(BaseCommand):
    help = "Generate a Web Push private key and print its public application server key."

    def add_arguments(self, parser):
        parser.add_argument("private_key_path")

    def handle(self, *args, **options):
        path = Path(options["private_key_path"]).expanduser().resolve()
        vapid = Vapid()
        vapid.private_key = ec.generate_private_key(ec.SECP256R1())
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as key_file:
                key_file.write(vapid.private_pem())
        except FileExistsError as error:
            raise CommandError("The private key file already exists; it was not overwritten.") from error
        except OSError as error:
            raise CommandError(f"Could not create the private key file: {error}") from error
        public = vapid.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        public_key = base64.urlsafe_b64encode(public).rstrip(b"=").decode("ascii")
        self.stdout.write(f"Private key file: {path}")
        self.stdout.write(f"WEB_PUSH_PUBLIC_KEY={public_key}")