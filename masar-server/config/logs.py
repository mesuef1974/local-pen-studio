"""Rotating log files in var/, outside git. Warnings and errors of Django, and the worker's job lines."""

MAX_BYTES = 1_000_000
BACKUPS = 3


def logging_config(role, folder):
    """`role` names the file: the server and the worker are separate processes, and two processes
    cannot rotate one file on Windows. The file is opened on the first record, not at start."""
    handlers = ['console', 'file']
    return {
        'version': 1,
        'disable_existing_loggers': False,
        'formatters': {'line': {'format': '%(asctime)s %(levelname)s %(name)s: %(message)s'}},
        'handlers': {
            'console': {'class': 'logging.StreamHandler', 'formatter': 'line'},
            'file': {
                'class': 'logging.handlers.RotatingFileHandler',
                'filename': str(folder / f'{role}.log'),
                'maxBytes': MAX_BYTES,
                'backupCount': BACKUPS,
                'encoding': 'utf-8',
                'delay': True,
                'formatter': 'line',
            },
        },
        'root': {'handlers': handlers, 'level': 'WARNING'},
        'loggers': {
            'django': {'handlers': handlers, 'level': 'WARNING', 'propagate': False},
            # One line per request would fill the file: the pages poll. Refusals and failures are kept.
            'django.server': {'handlers': handlers, 'level': 'WARNING', 'propagate': False},
            'masar': {'handlers': handlers, 'level': 'INFO', 'propagate': False},
        },
    }
