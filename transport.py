"""HTTP transport shared by the CLI, benchmarks and service clients."""

import json
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def post(url, data, token, timeout, auth="bearer"):
    headers = {"Content-Type": "application/json"}
    if token:
        if auth == "api-key":
            headers["api-key"] = token
        else:
            headers["Authorization"] = "Bearer " + token
    req = Request(url, json.dumps(data).encode(), headers)
    return build_opener(NoRedirect).open(req, timeout=timeout)


def events(response):
    if response.headers.get_content_type() == "application/json":
        yield "replay", json.load(response)
        return
    event = None
    for line in response:
        if line.startswith(b"event:"):
            event = line[6:].strip().decode()
        elif line.startswith(b"data:"):
            yield event, json.loads(line[5:])
            if event == "end":
                return
    raise OSError("Incomplete SSE response")
