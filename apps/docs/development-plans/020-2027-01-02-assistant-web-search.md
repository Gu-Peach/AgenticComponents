# 020 工作台助手联网搜索与答复复核

2027-01-02 · [操作说明](../workbench-assistant.md#020-联网搜索) · [两次实测回执](evidence/020/search-receipts.json) · [会话模式](evidence/020/session-mode.png) · [工具记录与来源](evidence/020/verified-turn.png)

## 问题与处理

此前用户启用联网后，模型仍可能把“你认不认识某人”理解为闲聊，直接回答“不认识”。当时的事件记录只保留了模型用量和答复，无法据此还原旧消息的联网权限。

现在每条新消息分别记录授权模式和实际工具回执。地球按钮单击只授权本轮。右侧菜单还可选择本轮必须检索，或明确允许本会话按需检索。切换、新建会话及刷新页面均清除会话授权。旧消息不补写推测的状态。

| 环节 | 行为 | 主要实现 |
| --- | --- | --- |
| 发送 | 普通提问携带授权。运行故障自动回合、快捷作业和程序按钮不继承检索权限。纯文本端点禁用联网控件。 | [状态](../../src/stores/conversations.ts) · [面板](../../src/features/agent/ConversationPanel.tsx) |
| 判断 | 在明确授权下，先排除禁搜、生产委托、私密信息和普通问候。对人物、机构、术语、型号、近期动态等问题优先检索。 | [检索判断](../../src/server/assistant/searchReview.ts) · [工具权限](../../src/server/assistant/tools.ts) |
| 复核 | 需要复核时暂存第一版答复。模型漏搜且问题需要公开依据，或草稿表示无法确认时，用本条提问中的公开词补查。模型已调用时不重复查询。 | [主循环](../../src/server/assistant/loop.ts) |
| 联网 | 查询前核对免费计划、按量付费状态及剩余额度。每轮最多一次基础搜索。无来源时说明未查到，拒绝或失败时显示诊断。 | [Tavily 适配器](../../src/server/assistant/search.ts) |
| 作答 | 只把当前问题、检索词和来源摘要交给本轮最终答复，停用全部工具。流式展示答复、来源编号和工具回执。 | [事件](../../src/server/assistant/history.ts) · [会话显示](../../src/features/agent/Turn.tsx) |

## 验收

- 带空格的人名问题在离线回放中覆盖了用户关闭联网、模型漏搜、模型主动搜索和下一轮自动复位。两条开启路径各产生一次模拟检索，均合并了中文姓名中误加的空格。
- 对 [019 对话清单](fixtures/019/cases.json)的 121 个用例、193 条用户输入逐条打开联网选项，均未进入可检索范围。本项只检查联网权限，不重复运行 019 的整套仿真。
- 真实网页中两次输入“你认不认识钱学 森”。`qwen4-35b-a3b` 首轮均直接结束。工作台通过 `search-review` 补搜“钱学森”，每次得到 4 条公开来源。两次合计 4 次模型请求、4,714 个 token、2 个免费搜索积分。第一次浏览器断言多写了分隔点，已修正并再次从输入到刷新完整通过。图中为第二次真实回执在同一工作台界面的回放。
- 逐项核对了引用编号是否落在返回列表内。该检查不评价各来源的事实准确性。公开关键词识别采用规则和模型判断，仍可能误判；遇到同名或指代不明应补充单位、领域或完整名称。

## 复验

在 `apps/` 目录下运行以下命令。离线单测模拟模型和服务端响应。浏览器离线用例拦截助手接口，使用已完成构建的工作台。

```powershell
node node_modules/vitest/vitest.mjs run tests/assistant-search.test.ts
node node_modules/@playwright/test/cli.js test e2e/assistant-search.spec.ts --grep-invert "真实公开人物"
```

以下真实用例使用已运行在 3000 端口的开发服务。需配置模型与 Tavily 免费账户，会产生模型调用和搜索用量。单独启动测试终端，结束后移除临时开关。

```powershell
$env:AC_MANAGED_TEST_SERVER = "1"
$env:AC_SEARCH_DEV = "1"
$env:AC_SEARCH_LIVE = "1"
try {
  node node_modules/@playwright/test/cli.js test e2e/assistant-search.spec.ts --workers=1 --reporter=list
} finally {
  Remove-Item Env:AC_SEARCH_LIVE, Env:AC_SEARCH_DEV, Env:AC_MANAGED_TEST_SERVER
}
```
