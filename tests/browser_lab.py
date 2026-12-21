"""Start a disposable Studio plus stub for browser tests. No production service is used."""

import tempfile
from pathlib import Path
from unittest.mock import patch

from test_studio_v2 import Lab, fake_server

from clsp.experiment02.design import atomic
from clsp.pilot03.study import manifest
from clsp.studio import server as studio
from clsp.studio.adapters import Originality


def main():
    fake = fake_server()
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(Originality, "history", return_value=({}, {})),
    ):
        root = Path(tmp).resolve()
        atomic(root / "reports/trigeiro-audit/settings.json", {})
        atomic(
            root / "research_runs/formal-01/state.json",
            dict(
                manifest=manifest("formal-01", "formal", size=(3, 5), replications=1),
                generations={},
                cases={},
            ),
        )
        with studio.ThreadingHTTPServer(("127.0.0.1", 0), studio.Handler) as http:
            http.runner = studio.Runner(Lab(root, fake.server_port))
            print(http.server_port, flush=True)
            try:
                http.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                http.runner.pool.shutdown()
                fake.shutdown()
                fake.server_close()


if __name__ == "__main__":
    main()
