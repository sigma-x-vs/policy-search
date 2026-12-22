from types import SimpleNamespace as Object

from policy_search.embeddings import Embeddings


class Client:
    """Counts the letters a and b, and answers out of order as a real service may."""

    def __init__(self):
        self.embeddings, self.calls = self, 0

    def create(self, model, input):
        self.calls += 1
        data = [Object(index=i, embedding=[t.count("a"), t.count("b") + 0.1]) for i, t in enumerate(input)]
        return Object(data=data[::-1], usage=Object(prompt_tokens=len(input)))


def test_ranking_and_cache(tmp_path):
    client = Client()
    index = Embeddings(client, "m", tmp_path)
    index.index(["aaa", "bbb"])
    assert [i for i, _ in index.rank("bb", [0, 1])] == [1, 0]
    assert [i for i, _ in index.rank("bb", [0])] == [0]
    assert index.rank("bb", []) == []
    calls = client.calls
    again = Embeddings(client, "m", tmp_path)
    again.index(["aaa", "bbb"])
    assert client.calls == calls
    again.index(["aaa", "changed"])
    assert client.calls == calls + 1
