"""The little of the DevTools protocol that the checks need."""
import json
import time
import urllib.request

import websocket

BASE = 'http://127.0.0.1:9222'


def targets():
    with urllib.request.urlopen(BASE + '/json', timeout=20) as r:
        return json.load(r)


class Page:
    def __init__(self, match, wait=40):
        end = time.time() + wait
        while True:
            try:
                found = [t for t in targets() if match in t['url']]
            except OSError:
                found = []
            if found:
                break
            if time.time() > end:
                raise SystemExit(f'no page with {match}')
            time.sleep(1)
        self.url = found[0]['url']
        self.ws = websocket.create_connection(found[0]['webSocketDebuggerUrl'], timeout=60,
                                              suppress_origin=True)
        self.id, self.events = 0, []

    def call(self, method, **params):
        self.id += 1
        self.ws.send(json.dumps({'id': self.id, 'method': method, 'params': params}))
        while True:
            message = json.loads(self.ws.recv())
            if message.get('id') == self.id:
                if 'error' in message:
                    raise RuntimeError(f"{method}: {message['error']}")
                return message['result']
            self.events.append(message)

    def js(self, expression):
        got = self.call('Runtime.evaluate', expression=expression, awaitPromise=True,
                        returnByValue=True, userGesture=True)
        if 'exceptionDetails' in got:
            raise RuntimeError(json.dumps(got['exceptionDetails'])[:600])
        return got['result'].get('value')
