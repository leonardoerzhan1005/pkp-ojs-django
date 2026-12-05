"""Verify passwords imported from OJS.

OJS 3.x stores password_hash() output (bcrypt, "$2y$..."). Imported users keep that
hash as "ojs_bcrypt$<hash>". On the first successful login Django re-hashes the
password with the default hasher (PBKDF2), because this hasher is not the preferred one.
"""
import bcrypt
from django.contrib.auth.hashers import BasePasswordHasher, mask_hash


class OJSBcryptPasswordHasher(BasePasswordHasher):
    algorithm = "ojs_bcrypt"

    def salt(self):
        return bcrypt.gensalt().decode()

    def encode(self, password, salt):
        return f"{self.algorithm}${bcrypt.hashpw(password.encode(), salt.encode()).decode()}"

    def decode(self, encoded):
        algorithm, hash_ = encoded.split("$", 1)
        assert algorithm == self.algorithm
        return {"algorithm": algorithm, "hash": hash_, "salt": hash_[:29]}

    def verify(self, password, encoded):
        hash_ = self.decode(encoded)["hash"]
        # PHP writes "$2y$"; the bcrypt library knows the same algorithm as "$2b$".
        if hash_.startswith("$2y$"):
            hash_ = "$2b$" + hash_[4:]
        try:
            return bcrypt.checkpw(password.encode(), hash_.encode())
        except ValueError:
            return False

    def safe_summary(self, encoded):
        return {"algorithm": self.algorithm, "hash": mask_hash(self.decode(encoded)["hash"])}

    def harden_runtime(self, password, encoded):
        pass
