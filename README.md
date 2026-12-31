# WebUI-Local

Open WebUI set up for local, agentic chat on any Linux with Podman or Docker. Chat only: no picture tools.

    sudo dnf install podman        # Fedora, Rocky, RHEL
    sudo apt install podman curl   # Debian, Ubuntu

    git clone https://github.com/PaulKMandal/WebUI-Local && cd WebUI-Local
    ./webui-local install          # builds the model server once, and adds WebUI-Local to the applications menu
    ./webui-local models           # what can be downloaded
    ./webui-local download gemma4

Then start **WebUI-Local** from the menu. It opens in a window of its own, without tabs or an address bar. Closing the
window leaves it running, and models are unloaded after 15 idle minutes; "Stop and free the memory" in the menu entry
ends it. In a terminal: `./webui-local open`, `start` and `stop`.

The window uses Chromium, Chrome, Brave, Edge or Vivaldi if there is one, and otherwise Firefox.

You need an x86-64 computer and enough memory for a model; `models` shows how much each one takes. Any other chat model in
GGUF format works too: put it in the models folder and start again.

## Graphics
Models run through Vulkan. The drivers are in the container, so the ones from your distribution do not matter.
- **AMD and Intel:** used automatically. On Debian your user may need `sudo usermod -aG render $USER` and a new login.
- **NVIDIA:** install the NVIDIA Container Toolkit and set `GPU=nvidia`.
- **None:** models run on the processor, slowly.

## Settings
Write them as `NAME=value` lines in `~/.config/webui-local/config`, then start again. `./webui-local help` lists them all.

    MODELS=/data/models    # default: ~/.local/share/webui-local/models
    DEFAULT_MODEL=gemma4
    GPU_GB=20              # memory for models, if the detected amount is wrong

Your own models with tuned settings go in `~/.config/webui-local/models.json`, in the format of `models.json` here.

## Long documents and long chats
Older messages are summarized by themselves when 75% of the context is used. `COMPACT_AT=60` changes that, and
`AUTOCOMPACT=no` turns it off. Type `/compact` in a chat to do it at once, and `/status` to see how full the context is.

For more room, set for example `CTX=131072` and
start again; most of these models go up to 262144 tokens. Qwen3.6 and Gemma 4 take about 0.7 GB more memory for every
further 32K tokens. The real price is time: the model has to read everything once, and a laptop may need several minutes
for a very long text. After that, only what is new is read.

## Tools left out by default
Every request carries the description of every tool, so two groups are off. `EXTRA_TOOLS=yes` turns them on.
- **Knowledge base:** collections of your own documents that a model can search by itself. Attaching a file to a chat works
  without it.
- **Skills:** saved instructions for a kind of task, which a model can look up, follow and write.

## What differs from a stock Open WebUI
It is the official Open WebUI image with other settings (`webui.env`):
- Models are loaded when used, swapped when memory is short, and unloaded after 15 idle minutes.
- "Loading X, usually about N s", then "Loaded X in N s" above a reply. The banner links to a page of load times and to "Unload models".
- Reply speed and token counts with each reply.
- Web search (DuckDuckGo) and Python in the browser are on in new chats; subagents are on, one at a time.
- Old messages are summarized before the 32K context is full; see above.
- Calendar and scheduled automations are off, because their tool descriptions take up context.
- No terminal, no external tool servers, and no login: it can be reached from this computer only.
- No automatic tags or follow-up suggestions, which would run the model again after each reply.

Open WebUI stores most of these settings at the first start. Change them later in its Admin Settings, not in `webui.env`.

Chats are in the container volume `webui-local-data`. Another model server on the same computer does not know how much
memory this one uses, so do not have models loaded in both.

## Files
| File | Purpose |
|---|---|
| `webui-local` | starts and stops everything |
| `models.json` | known models, with settings tuned on a Radeon 890M |
| `webui.env` | Open WebUI settings |
| `server/` | the model server image: llama.cpp and llama-swap |
| `desktop/` | icon, and the style that hides the bars in Firefox |
| `patches/` | the loading line and the load times, for llama-swap 280 |
| `flake.nix`, `start.sh` | the same without containers, for Nix: `nix run` |
| `tests/chat.py` | `--fake` tests the Nix version without a model; `tests/chat.py gemma4 "question"` asks a running one |
| `tests/agent.py` | gives running models small jobs that need several tools, and checks the results |
