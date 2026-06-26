# -*- coding: utf-8 -*-
import os


NOLICENSE_ENV_VAR = "SEEDANCE_NOLICENSE"
TRUE_VALUES = {"1", "true", "yes", "on", "nolicense", "no_license"}


def is_nolicense_mode(environ=None):
    environ = environ if environ is not None else os.environ
    return str(environ.get(NOLICENSE_ENV_VAR) or "").strip().lower() in TRUE_VALUES
