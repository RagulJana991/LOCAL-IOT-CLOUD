import base64

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa


class FirmwareSignatureService:

    @staticmethod
    def verify_rsa_signature(
        payload: bytes,
        signature_base64: str,
        public_key_path: str,
    ) -> bool:
        try:
            with open(public_key_path, "rb") as key_file:
                public_key = serialization.load_pem_public_key(
                    key_file.read()
                )

            if not isinstance(public_key, rsa.RSAPublicKey):
                return False

            signature = base64.b64decode(
                signature_base64,
                validate=True,
            )

            public_key.verify(
                signature,
                payload,
                padding.PSS(
                    mgf=padding.MGF1(hashes.SHA256()),
                    salt_length=padding.PSS.MAX_LENGTH,
                ),
                hashes.SHA256(),
            )
            return True
        except (InvalidSignature, ValueError, OSError, Exception):
            return False
