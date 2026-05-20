import random
import pytest
from think_scrubber import StreamingThinkScrubber, scrub_string, scrub_stream

def test_static_scrub():
    assert scrub_string("hello") == "hello"
    assert scrub_string("<think>secret</think>hello") == "hello"
    assert scrub_string("hello <think>secret</think> world") == "hello  world"
    assert scrub_string("<think>a</think>\n<think>b</think>c") == "\nc"
    assert scrub_string("hello </think>") == "hello "

def test_streaming_scrub():
    scrubber = StreamingThinkScrubber()
    assert scrubber.feed("hello\n") == "hello\n"
    assert scrubber.feed("<thi") == ""
    assert scrubber.feed("nk>secret") == ""
    assert scrubber.feed("</think> world") == " world"
    assert scrubber.flush() == ""

def test_boundary_isolated_only():
    # Only strip <think> when it occurs at a newline boundary/start
    scrubber = StreamingThinkScrubber()
    assert scrubber.feed("prose with a <think> inline") == "prose with a <think> inline"
    scrubber.reset()
    assert scrubber.feed("line1\n<think>secret</think>line2") == "line1\nline2"

@pytest.mark.asyncio
async def test_scrub_stream_async():
    async def make_stream():
        yield "<thi"
        yield "nk>secret</"
        yield "think>Hello World"

    results = []
    async for chunk in scrub_stream(make_stream()):
        results.append(chunk)

    assert "".join(results) == "Hello World"

def test_split_open_tags_at_boundary():
    scrubber = StreamingThinkScrubber()
    assert scrubber.feed("<thi") == ""
    assert scrubber.feed("nk>secret thoughts") == ""
    assert scrubber.feed(" continue</think>") == ""
    assert scrubber.feed(" World") == " World"
    assert scrubber.flush() == ""

def test_split_close_tags_starting_at_boundary():
    scrubber = StreamingThinkScrubber()
    assert scrubber.feed("<think>secret") == ""
    assert scrubber.feed(" thoughts </thi") == ""
    assert scrubber.feed("nk> World") == " World"
    assert scrubber.flush() == ""

def test_multiple_tag_types():
    scrubber = StreamingThinkScrubber()
    assert scrubber.feed("<thinking>a</thinking>") == ""
    assert scrubber.feed("<reasoning>b</reasoning>") == ""
    assert scrubber.feed("<thought>c</thought>") == ""
    assert scrubber.feed("<REASONING_SCRATCHPAD>d</REASONING_SCRATCHPAD>") == ""

def test_strips_orphan_close_tags():
    scrubber = StreamingThinkScrubber()
    assert scrubber.feed("Hello </think> World") == "Hello World"

def test_flushes_non_tag_partials():
    scrubber = StreamingThinkScrubber()
    assert scrubber.feed("Hello <thi") == "Hello "
    assert scrubber.flush() == "<thi"

def test_discards_partial_reasoning_at_end():
    scrubber = StreamingThinkScrubber()
    assert scrubber.feed("<think>secret thoughts") == ""
    assert scrubber.flush() == ""

def test_random_chunk_size_streaming():
    input_text = ("Here is some prose.\n<think>Reasoning block 1\nwith multiple lines.</think>\n"
                  "More prose here\n<thought>hidden thought</thought>\nand some more.\n"
                  "\n<REASONING_SCRATCHPAD>Another scratchpad block</REASONING_SCRATCHPAD>\n"
                  "Trailing prose:\n<think>this is blocked too at end")
    
    expected = ("Here is some prose.\n\n"
                "More prose here\n\nand some more.\n"
                "\n\n"
                "Trailing prose:\n")

    chunk_sizes = [1, 2, 5, 13, 27, 100]
    for size in chunk_sizes:
        scrubber = StreamingThinkScrubber()
        output = ""
        for i in range(0, len(input_text), size):
            output += scrubber.feed(input_text[i:i+size])
        output += scrubber.flush()
        assert output == expected

def test_noise_fuzzing():
    characters = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 '
    random.seed(42)
    raw = ""
    expected = ""
    
    for _ in range(100):
        if random.random() < 0.3:
            tag = "think" if random.random() < 0.5 else "reasoning"
            raw += f"\n<{tag}>hidden content</{tag}>\n"
            expected += "\n\n"
        else:
            c = random.choice(characters)
            raw += c
            expected += c

    raw += "\n<think>unclosed trailing content"
    expected += "\n"

    scrubber = StreamingThinkScrubber()
    result = ""
    idx = 0
    while idx < len(raw):
        take = random.randint(1, 5)
        result += scrubber.feed(raw[idx:idx+take])
        idx += take
    result += scrubber.flush()

    assert result == expected
