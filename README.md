# think-scrubber

Stateful streaming reasoning tag scrubber for AI agents.

## Usage

```python
from think_scrubber import StreamingThinkScrubber

scrubber = StreamingThinkScrubber()
print(scrubber.feed("Hello <think>secret thought</think> world!"))
# "Hello  world!"
```
