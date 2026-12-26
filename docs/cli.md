# Command-line tools

Use `atm --version` to check the installed version and `atm --help` for
syntax. The default file is `config.yml` in the working directory.

| Goal | Command | Can change torrents? |
|---|---|---|
| Check the file offline | `atm validate -c FILE` | No |
| Print normalized YAML | `atm format -c FILE` | No |
| Check the current selection | `atm preview -c FILE` | No |
| Explain a selection | `atm explain [HASH_OR_NAME] -c FILE` | No |
| Preview continuously | `atm daemon --view -c FILE` | No |
| Apply tasks once | `atm run -c FILE` | **Yes** |
| Apply on schedule | `atm daemon -c FILE` | **Yes** |
| Save a snapshot | `atm snapshot -c FILE -o NEW.jsonl` | No |
| Collect samples | `atm record -c FILE --duration 5m -o NEW.jsonl` | No |
| Replay | `atm evaluate -c FILE --snapshot DATA` | No |
| Compare | `atm compare OLD.yml NEW.yml --snapshot DATA` | No |

**Flag-only invocation defaults to run.** For example, `atm -c FILE` runs
live unless you pass `--view` or set tasks to observe. Prefer explicit commands.

- `-c`, `--conf`, `--config`: YAML file.
- `--client NAME`, `-t TASK` or `--task TASK`: restrict which tasks run.
- `-v` or `--view`: disable mutations. `--loop` repeats `run` or `preview`.
- `-l DIR` or `--log DIR`: log directory, default current directory.
  `-d` or `--debug` enables additional logging.
- `--duration` defaults to 120 seconds. See [recording options](replay.md)
  before using `--inspect-files` or `--include-identifiers`.

## Discover keywords

```sh
atm help seeded-time
atm list counters
atm list filters
atm list conditions
atm list limits
atm list actions
atm list client
atm list task
atm schema > atm.schema.json
```

The schema provides editor hints for canonical keys. Use `validate` for full
checking. `format` prints to standard output, expands aliases, converts
structured filters to expressions and drops comments. It does not edit the
source file. Write to a **different** file and keep it private: literal
credentials remain in the output.
