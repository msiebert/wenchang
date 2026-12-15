# Customizing the prompts

The agent behaves the way the memory prompt tells it to. wenchang ships most of that prompt and leaves four slots for you to fill in. You also choose how the tools are named and described.

You can read the finished prompt in three places over MCP: it is the server's `instructions`, it is the resource `wenchang://memory-prompt`, and it is the second text block of a successful `get_memory_index` result, for clients that ignore `instructions`. Your `purpose` also opens the `get_memory_index` tool description, so keep it short and specific. In Python, `build_memory_prompt(slots)` returns it as markdown with `##` headings and no top-level heading, so a host can nest it in its own system prompt. Without MCP, that is how you give it to the model. [The full prompt](#full-prompt) shows the whole text.

## The four slots {#slots}

`wenchang.prompts.PromptSlots` holds the text that is specific to your deployment. The example below configures an assistant for novelists. Every field is a string and must not be empty. The generic sections of the prompt only say "shared scope", "private scope", and "the `system/` area", so your slots have to say which of your scopes are which.

| Slot | Required | What it does | When to change it |
| --- | --- | --- | --- |
| `purpose` | yes | One or two sentences naming your product and when to use memory. It opens the first section, "Memory". | Always set it. It is how the agent knows what the memory is for. |
| `scope_guidance` | yes | Which scopes exist, which are shared and which private, who may write each, and the rules for each. Becomes the "Scopes" section. | Whenever your scopes or write rules change. This is where you set ask-before-write rules and how to choose a scope. |
| `seed_areas` | yes | The starting areas in each scope, as lowercase slugs, and which scopes have a `system/` area. Becomes "Seed areas". | To steer where facts go. List areas, or tell the agent to pick its own. |
| `systems_of_record` | no | Which other systems hold canonical information and how to refer to their objects. `None` leaves the section out. | When the agent could otherwise copy data that lives elsewhere, such as the manuscript text or an editor's query tracker. |

<!--include python prompt_slots.py-->

### Scope guidance {#scope-guidance}

This slot does the most work. A scope name alone tells the agent nothing, so say what each one means and when to use it. Useful things to include:

- Who can see each scope and who can write it. The agent cannot see your roles. If only admins may write `organization`, say so, or it will try and get an error.
- When to ask before writing. The example needs no ask for `user` or `project`. Add an ask rule for any scope where a wrong write is costly.
- What to do when a new fact contradicts a stored one.
- A test for choosing a scope, with one example per scope. The example below uses "scope a fact by who it is true for, not who said it".

### Seed areas, or none {#areas}

Seeding areas gives the agent a starting shape: `preferences`, `workflows`, `people`. It keeps files consistent from the first session. The agent can still create other areas.

If you would rather let the agent decide, say that in the slot, for example "No fixed areas. Create areas as subjects need them." The slot cannot be empty, but its text can say there is no list. Seed areas if other code or people will rely on the layout. Leave them open if you would rather see what the agent comes up with.

### Systems of record {#sor}

If a fact is canonical somewhere else, memory should point to it and not copy it. This slot lists those systems. The shipped text adds the rule: never copy their contents, refer to objects by name or ID, store only what the system lacks, and ask the user which is right when memory and the system disagree.

## The fixed sections {#fixed}

These sections ship with the library and are the same for every deployment. They are listed in assembly order. `SECTION_ORDER` in `wenchang.prompts` gives the section ids.

| Heading | What it tells the agent |
| --- | --- |
| Memory | Your `purpose`, then how files are addressed. Call `get_memory_index()` at the start of every session. Name a file by its scope, area, and name. Split a subject that outgrows the file size limit. |
| Scopes | Your `scope_guidance`. |
| Seed areas | Your `seed_areas`. |
| Systems of record | The general rule, then your list. Left out if `None`. |
| Applying memory | Use a fact only if it changes the answer. Do not turn one mention into a trait. Take the user's name only from memory or from what they say. |
| Deciding what to remember | Label each line `[stated]`, `[observed]`, or `[inferred]`. Save a fact if it would help a future session. Write end dates into the text. Save facts as they come up, before answering. Write quietly: do not announce saves or name files unless the user asks. |
| What never to store | Financial account numbers, health or medical information about anyone, and anything indicating the user is a minor, in any scope. Also other private matters about anyone (relationships, household events, bereavement, legal or money trouble); only a practical effect on how to help is stored, never the matter or the reason. Extra care for shared scopes. |
| Filing | Put a fact in the file about its subject. Check the index for an existing file first. Update aliases and description on each write. |
| Choosing a write tool | `append_line` to add a fact, `replace_fact` to change or drop one, `write_file` to create or restructure, `delete_file` for a whole file. |
| Curated content | `system/` is read-only. Record a user's correction as a new line in a writable area, and answer from the correction. |
| Forgetting | Remove a fact completely, with no note that it existed. Ask first when a request would remove more than one fact. |

You cannot edit these sections through the slots. The prompt is a plain string, though. To add your own sections, append to the string and pass the same text to the server as both `instructions` and `prompt`:

<!--include python prompt_extra.py-->

Behavior depends on the model reading the text, and small wording changes can shift it. The repository has a behavioral eval harness that runs scripted scenarios against a real agent and grades what it stored. If you rewrite or extend prompt text, run scenarios of your own against it. See `evals/` in the repository.

## The full prompt {#full-prompt}

This is `build_memory_prompt` with each slot shown as its `{field}` placeholder. The section headings are the ones in the table above. The same text is available as a raw file: [memory-prompt.md](memory-prompt.md).

<!--include-prompt-->

## Names on the tools {#naming}

Four arguments name your deployment. `build_server` and `register_memory_tools` take all four; without MCP, `bind_tools` takes `product`, `tool_names`, and `source`, and `tool_schemas` takes `product` and `tool_names`.

- **`product`** (optional) puts your product's name in the first line of each tool description, so each tool says whose memory it is. With `product="Inkwell"`, `append_line` begins "Add one fact line to the end of an existing Inkwell memory file." Without it, descriptions are the tools' docstrings. It must be one non-empty line.
- **`tool_prefix`** (optional) registers the tools as `{tool_prefix}_get_memory_index`, `{tool_prefix}_read_file`, and so on. Use it if the server already has tools with those names, or if one server hosts several memories. It must be 1 to 64 letters, digits, `_` or `-`, starting and ending with a letter or digit. It is shorthand for `tool_names=prefixed_tool_names(tool_prefix)`, so the prompt, descriptions, and error messages name the prefixed tools.
- **`tool_names`** (optional) maps default tool names to the names you register, such as `{"read_file": "memory_read_file"}`; tools you leave out keep their names. Use it to rename only some tools or to give each its own name. Each name follows the `tool_prefix` rule, and two tools cannot share one. Every tool name in the library's prompt text, descriptions, and error guidance is rendered with the mapping; your slot text and `product` are never rewritten, so write your own text with the names you chose. Pass the same mapping to `memory_instructions` or `build_memory_prompt`. Passing both `tool_prefix` and `tool_names` raises `ValueError`.
- **`source`** (required) is the surface name written to each file's `sources` metadata. It does not appear in the prompt.

Next: [Identity and multi-tenant auth](identity.md).
