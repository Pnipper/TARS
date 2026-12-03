from tars.voice.text import SentenceChunker, clean_for_speech


def stream(text, step=3):
    c = SentenceChunker()
    out = []
    for i in range(0, len(text), step):
        out += c.feed(text[i:i + step])
    return out + c.flush()


def test_sentences_stream_out_in_order():
    out = stream("Hello there, Cooper. Dr. Brand is ready. Docking in 3.5 minutes! Ready?")
    assert out == ["Hello there, Cooper.", "Dr. Brand is ready.", "Docking in 3.5 minutes!", "Ready?"]


def test_code_blocks_are_not_spoken():
    out = stream("Here you go.\n```python\nprint('x. y. z.')\n```\nThat prints it.")
    assert "print(" not in " ".join(out)
    assert "I've put the code on screen." in out
    assert out[-1] == "That prints it."


def test_clean_for_speech():
    s = clean_for_speech("**Bold** move -> see [docs](https://x.io) at https://a.b/c & 90% `cmd`")
    assert s == "Bold move to see docs at the link on screen and 90 percent cmd"
