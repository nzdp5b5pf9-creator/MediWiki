"""Erreurs de la base, avec un message destiné à l'utilisateur."""

from __future__ import annotations


class ErreurBase(Exception):
    """La base n'est pas utilisable."""

    # Vrai si revenir à une sauvegarde peut résoudre le problème.
    restaurable = False


class ErreurCorruption(ErreurBase):
    restaurable = True


class ErreurSchema(ErreurBase):
    restaurable = True


class ErreurVersionFuture(ErreurBase):
    pass


class ErreurMigration(ErreurBase):
    pass
