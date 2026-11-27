"""Con el modelo real. Se salta si Ollama no está en marcha: `uv run pytest -m ollama`."""

import json
import urllib.request

import numpy as np
import pytest

from fdd_datos import config, vector

pytestmark = pytest.mark.ollama


@pytest.fixture(scope="module")
def emb():
    try:
        with urllib.request.urlopen(f"{config.OLLAMA_URL}/api/tags", timeout=2) as r:
            modelos = [m["name"].split(":")[0] for m in json.loads(r.read())["models"]]
    except OSError:
        pytest.skip("Ollama no está en marcha")
    if config.EMBED_MODELO not in modelos:
        pytest.skip(f"falta el modelo: ollama pull {config.EMBED_MODELO}")
    return vector.Ollama()


def test_dimension_y_norma(emb):
    m = emb.embed(["Volum d'aigua subministrada", "Analítiques de clor"])
    assert m.shape == (2, config.EMBED_DIM)
    assert np.allclose(np.linalg.norm(m, axis=1), 1, atol=1e-4)


def test_entiende_catalan(emb):
    agua, energia, pregunta = emb.embed([vector.DESCRIPCION["QUA"], vector.DESCRIPCION["ENE"],
                                         "Hi ha hagut valors de terbolesa fora de límit?"])
    assert pregunta @ agua > pregunta @ energia
