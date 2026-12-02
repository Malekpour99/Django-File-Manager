"""Email transport used by account services."""

from threading import Thread


class EmailThread(Thread):
    def __init__(self, email_object):
        super().__init__()
        self.email_object = email_object

    def run(self):
        self.email_object.send()
