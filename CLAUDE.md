@AGENTS.md

## Claude Code 專屬

- 派工的模型對應:規格(proposal、design、delta specs、tasks)用 Opus subagent;實作用 Sonnet subagent;驗證用**另一個** Opus subagent(MUST NOT 是實作者)。
