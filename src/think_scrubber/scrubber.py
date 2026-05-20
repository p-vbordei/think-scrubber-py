from typing import List, Tuple, Generator, AsyncGenerator, Union, AsyncIterable, Iterable

class StreamingThinkScrubber:
    OPEN_TAG_NAMES = (
        "think",
        "thinking",
        "reasoning",
        "thought",
        "REASONING_SCRATCHPAD",
    )
    OPEN_TAGS = [f"<{name}>" for name in OPEN_TAG_NAMES]
    CLOSE_TAGS = [f"</{name}>" for name in OPEN_TAG_NAMES]
    MAX_TAG_LEN = max(len(t) for t in (OPEN_TAGS + CLOSE_TAGS))

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """Reset all state. Call at the top of every new turn."""
        self.in_block = False
        self.buf = ""
        self.last_emitted_ended_newline = True

    def feed(self, text: str) -> str:
        """Feed one delta; return the scrubbed visible portion."""
        if not text:
            return ""
        buf = self.buf + text
        self.buf = ""
        out: List[str] = []

        while buf:
            if self.in_block:
                close_idx, close_len = self.find_first_tag(buf, self.CLOSE_TAGS)
                if close_idx == -1:
                    # Hold back potential partial close tag prefix
                    held = self.max_partial_suffix(buf, self.CLOSE_TAGS)
                    self.buf = buf[-held:] if held > 0 else ""
                    return "".join(out)
                buf = buf[close_idx + close_len:]
                self.in_block = False
            else:
                pair = self.find_earliest_closed_pair(buf)
                open_idx, open_len = self.find_open_at_boundary(buf, out)

                if pair is not None and (open_idx == -1 or pair[0] <= open_idx):
                    start_idx, end_idx = pair
                    preceding = buf[:start_idx]
                    if preceding:
                        preceding = self.strip_orphan_close_tags(preceding)
                        if preceding:
                            out.append(preceding)
                            self.last_emitted_ended_newline = preceding.endswith("\n")
                    buf = buf[end_idx:]
                    continue

                if open_idx != -1:
                    preceding = buf[:open_idx]
                    if preceding:
                        preceding = self.strip_orphan_close_tags(preceding)
                        if preceding:
                            out.append(preceding)
                            self.last_emitted_ended_newline = preceding.endswith("\n")
                    self.in_block = True
                    buf = buf[open_idx + open_len:]
                    continue

                held_open = self.max_partial_suffix(buf, self.OPEN_TAGS)
                held_close = self.max_partial_suffix(buf, self.CLOSE_TAGS)
                held = max(held_open, held_close)

                if held > 0:
                    emit_text = buf[:-held]
                    self.buf = buf[-held:]
                else:
                    emit_text = buf
                    self.buf = ""

                if emit_text:
                    emit_text = self.strip_orphan_close_tags(emit_text)
                    if emit_text:
                        out.append(emit_text)
                        self.last_emitted_ended_newline = emit_text.endswith("\n")
                return "".join(out)

        return "".join(out)

    def flush(self) -> str:
        """Flush any buffered text."""
        if self.in_block:
            self.buf = ""
            self.in_block = False
            return ""
        tail = self.buf
        self.buf = ""
        if not tail:
            return ""
        tail = self.strip_orphan_close_tags(tail)
        if tail:
            self.last_emitted_ended_newline = tail.endswith("\n")
        return tail

    def find_first_tag(self, buf: str, tags: List[str]) -> Tuple[int, int]:
        buf_lower = buf.lower()
        best_idx = -1
        best_len = 0
        for tag in tags:
            idx = buf_lower.find(tag.lower())
            if idx != -1 and (best_idx == -1 or idx < best_idx):
                best_idx = idx
                best_len = len(tag)
        return best_idx, best_len

    def find_earliest_closed_pair(self, buf: str) -> Union[Tuple[int, int], None]:
        buf_lower = buf.lower()
        best = None
        for open_tag, close_tag in zip(self.OPEN_TAGS, self.CLOSE_TAGS):
            open_lower = open_tag.lower()
            close_lower = close_tag.lower()

            open_idx = buf_lower.find(open_lower)
            if open_idx == -1:
                continue
            close_idx = buf_lower.find(close_lower, open_idx + len(open_lower))
            if close_idx == -1:
                continue
            end_idx = close_idx + len(close_lower)
            if best is None or open_idx < best[0]:
                best = (open_idx, end_idx)
        return best

    def find_open_at_boundary(self, buf: str, already_emitted: List[str]) -> Tuple[int, int]:
        buf_lower = buf.lower()
        best_idx = -1
        best_len = 0
        for tag in self.OPEN_TAGS:
            tag_lower = tag.lower()
            search_start = 0
            while True:
                idx = buf_lower.find(tag_lower, search_start)
                if idx == -1:
                    break
                if self.is_block_boundary(buf, idx, already_emitted):
                    if best_idx == -1 or idx < best_idx:
                        best_idx = idx
                        best_len = len(tag)
                    break
                search_start = idx + 1
        return best_idx, best_len

    def is_block_boundary(self, buf: str, idx: int, already_emitted: List[str]) -> bool:
        if idx == 0:
            if already_emitted:
                return already_emitted[-1].endswith("\n")
            return self.last_emitted_ended_newline
        preceding = buf[:idx]
        last_nl = preceding.rfind("\n")
        if last_nl == -1:
            prior_newline = already_emitted[-1].endswith("\n") if already_emitted else self.last_emitted_ended_newline
            return prior_newline and preceding.strip() == ""
        return preceding[last_nl + 1:].strip() == ""

    def max_partial_suffix(self, buf: str, tags: List[str]) -> int:
        if not buf:
            return 0
        buf_lower = buf.lower()
        max_check = min(len(buf_lower), self.MAX_TAG_LEN - 1)
        for i in range(max_check, 0, -1):
            suffix = buf_lower[-i:]
            for tag in tags:
                tag_lower = tag.lower()
                if len(tag_lower) > i and tag_lower.startswith(suffix):
                    return i
        return 0

    def strip_orphan_close_tags(self, text: str) -> str:
        if "</" not in text:
            return text
        text_lower = text.lower()
        out: List[str] = []
        i = 0
        while i < len(text):
            matched = False
            if text_lower[i:i+2] == "</":
                for tag in self.CLOSE_TAGS:
                    tag_lower = tag.lower()
                    tag_len = len(tag_lower)
                    if text_lower[i:i+tag_len] == tag_lower:
                        j = i + tag_len
                        while j < len(text) and text[j] in " \t\n\r":
                            j += 1
                        i = j
                        matched = True
                        break
            if not matched:
                out.append(text[i])
                i += 1
        return "".join(out)


def scrub_string(text: str) -> str:
    """Scrub a static string of all reasoning blocks."""
    scrubber = StreamingThinkScrubber()
    return scrubber.feed(text) + scrubber.flush()


async def scrub_stream(stream: AsyncIterable[str]) -> AsyncGenerator[str, None]:
    """Scrub an asynchronous stream of chunks."""
    scrubber = StreamingThinkScrubber()
    async for chunk in stream:
        res = scrubber.feed(chunk)
        if res:
            yield res
    tail = scrubber.flush()
    if tail:
        yield tail
