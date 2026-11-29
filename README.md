
<div align="center">

![:name](https://count.getloli.com/@astrbot_plugin_qzone?name=astrbot_plugin_qzone&theme=minecraft&padding=6&offset=0&align=top&scale=1&pixelated=1&darkmode=auto)

# astrbot_plugin_qzone

_✨ [astrbot](https://github.com/AstrBotDevs/AstrBot) QQ空间对接插件 ✨_  

[![License](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](https://www.gnu.org/licenses/agpl-3.0.html)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![AstrBot](https://img.shields.io/badge/AstrBot-3.4%2B-orange.svg)](https://github.com/Soulter/AstrBot)

</div>

## 🤝 介绍

QQ 空间对接插件，支持定时发说说、查看说说、点赞、评论和 AI 写说说。表白墙投稿与审核已迁至独立的 `astrbot_plugin_campuswall` 插件。

## 📦 安装

- 直接在astrbot的插件市场搜索astrbot_plugin_qzone，点击安装，等待完成即可

- 也可以克隆源码到插件文件夹：

```bash
# 克隆仓库到插件目录
cd /AstrBot/data/plugins
git clone https://github.com/Zhalslar/astrbot_plugin_qzone

# 控制台重启AstrBot
```

## ⌨️ 配置

请前往插件配置面板进行配置

在「连接」组的「QQ 空间后端」中选择请求方式（`connection.backend`），保存后重载插件。

- `web`（默认）使用 QQ 空间网页接口，保留查看访客功能。
- `onebot` 使用已连接的 OneBot 客户端，要求实现支持 QQ 空间扩展 action（例如 SnowLuma v2.2.0）。可读取好友动态、说说和评论，也可发布、删除、点赞和回复。SnowLuma 的扩展 action 暂无访客查询，楼中楼详情取决于服务端内联返回的回复。

### 提示词说明

- 聊天触发生成时使用当前会话在 AstrBot 中生效的人格。定时发说说和定时评论使用 AstrBot 的 Agent Runner 配置中选定的人格。
- `publish.post_prompt`、`comment.comment_prompt` 和 `comment.reply_prompt` 分别提供写说说、评论和回评的任务要求，和 AstrBot 人格一起交给模型。
- 场景提示词支持 `{current_time}` 和 `{scene}` 占位符。生成时会补充所需的当前时间和输出格式要求。

### 聊天记录来源

- 定时生成说说时只读取最近 `publish.post_days` 天内（按日期）的聊天记录。
- 未指定群聊时，先跳过 `publish.ignore_groups` 中的群聊，再随机抽取最多 `publish.group_session_pool` 个候选会话，依次尝试直至找到聊天记录。

说说和系统消息统一使用内置卡片渲染器，不再需要配置渲染器或外部样式目录。卡片渲染未生成图片时，发送原始文本。

### 定时调度说明

- `publish.publish_cron` 和 `comment.comment_cron` 由 AstrBot 按 Cron 时间执行，留空可禁用对应任务。例如 `30 23 * * *` 表示每天 23:30。插件沿用 AstrBot 的时区设置，未设置时使用 `Asia/Shanghai`。
- 星期按标准 crontab 解释，`0` 或 `7` 表示周日，`1` 表示周一。
- 任务会显示在 AstrBot 的定时任务列表中。插件重载后以插件配置中的时间为准。

### 随机评论和通知

- `comment.read_prob` 控制聊天消息触发评论的概率。随机评论时会跳过 `comment.ignore_users` 中的用户。
- `comment.like_when_comment` 控制评说说命令和自动评论成功后是否给该说说点赞。
- 「展示与通知」中的 `display.manage_group` 指定定时任务的通知群。留空时私信 Bot 管理员。
- `display.comment_notification` 控制聊天随机触发评论后的反馈。可选「当前会话」（默认）、「Bot管理员」（私信已配置的管理员）和「不通知」。选择「不通知」时仍会评论说说。

## 🐔 使用说明（QzonePlugin）

### 一、基础说明

- **默认查看的是“好友动态流”**
- **@某人 / @QQ号**：表示查看该用户的 QQ 空间
- **序号从 0 开始**
  - `0` = 最新一条
  - `-1` = 最后一条
- 支持 **范围语法**：`2~5`
- 机器人在需要评论 / 回复时，会 **自动排除自己的评论**


### 二、命令一览表

| 命令 | 别名 | 权限 | 参数 | 功能说明 |
|----|----|----|----|----|
| 查看访客 | - | ADMIN | - | 查看 QQ 空间最近访客列表 |
| 看说说 | 查看说说 | ALL | `[@群友] [序号/范围]` | 查看说说（自动拉取完整详情） |
| 评说说 | 评论说说、读说说 | ALL | `[@群友] [序号/范围]` | 给说说评论（可配置自动点赞） |
| 赞说说 | - | ALL | `[@群友] [序号/范围]` | 给说说点赞 |
| 发说说 | - | ADMIN | `<文本> [图片]` | 立即发布一条说说 |
| 删说说 | - | ADMIN | `<短编号>` | 删除机器人发布的说说 |
| 回评 | 回复评论 | ALL | `[短编号] [评论索引]` | 读取所选说说的最新评论列表并回复 |

管理员可以让 AI 用 `llm_publish_feed` 发布。工具的 `images` 接收图片地址数组，支持 HTTP(S) URL 和 AstrBot 临时目录内的绝对路径，包括其他工具返回的图片缓存路径。省略 `images` 时，默认使用当前消息和引用消息里的图片，可通过 `get_image=false` 关闭。传入 `images: []` 时只发布正文。

`llm_view_feed` 默认查动态流，传 `user_id` 时查指定 QQ 号。工具用从 0 开始的 `pos` 指定起点，单传 `pos` 查一条，搭配 `num` 可指定范围。例如 `pos=3, num=3` 对应第 4 至第 6 条。结果返回 `posts` 数组，每项含有和聊天卡片对应的短编号 `selection`。传入 `selection` 可重看最近查看或发布的某条说说，点赞须明确指定单条。

`看说说` 和 `llm_view_feed` 未指定查询位置或条数时，使用「展示与通知」中的「查看说说的默认条数」（`display.default_view_count`），可通过滑条选择 1 至 20 条，默认 3 条。聊天命令的序号从 `1` 开始，如 `看说说 2` 和 `看说说 @某人 4~6`。

`看说说`、`赞说说` 和 `评说说` 指定群友时查对方的说说列表，省略 @ 时查动态流。点赞和评论命令省略序号时默认查第 1 条。查询范围内的可用说说不足时，最多往后补查 3 个位置。评论会跳过机器人自己发布或已经评论过的说说。

回评或删除时，从 `1` 开始按卡片显示顺序计数。例如 `回评 2` 选中第二张卡片。只看一条或刚发了一条时用 `1`。编号按机器人、会话和操作者保存，有效期为 15 分钟。新的查看结果或发布会更新编号，失效后可用 `看说说` 重新查看。

`llm_comment_feed`、`llm_delete_feed`、`回评` 和 `删说说` 共用这套短编号。评论可指定正文或由插件生成，删除仅限管理员操作机器人发布的说说。

`回评` 省略短编号时使用 `1`。评论索引跳过机器人自己的评论，从 `0` 开始，负数从末尾计算，默认 `-1` 回复最后一条可回复的评论。

插件直接从 QQ 空间读取说说和评论。自动评论优先检查远端评论列表，并在当前进程内记住最近成功发送的评论。

## 三、命令使用示例

```text
看说说
评说说 2
赞说说 @某人 1~3
看说说 @某人 1~3
回评 2 0
```

管理员刚发布一条说说后，可以用 `删说说 1` 删除它。

### 效果图

## 💡 TODO

- [x] 发说说
- [x] 点赞说说（接口显示成功，但实测点赞无效）
- [x] 评论说说
- [x] 定时自动发说说、日记
- [x] 定时自动评论、点赞好友的说说
- [x] LLM发说说
- [ ] LLM配图
- [ ] 自动上网冲浪写说说

## 👥 贡献指南

- 🌟 Star 这个项目！（点右上角的星星，感谢支持！）
- 🐛 提交 Issue 报告问题
- 💡 提出新功能建议
- 🔧 提交 Pull Request 改进代码

## 📌 注意事项

- 想第一时间得到反馈的可以来作者的插件反馈群（QQ群）：460973561（不点star不给进）

## 🤝 鸣谢

- 部分代码参考了[CampuxBot项目](https://github.com/idoknow/CampuxBot)，由作者之一的Soulter推荐

- [QQ 空间爬虫之爬取说说](https://kylingit.com/blog/qq-空间爬虫之爬取说说/)
  感谢这篇博客提供的思路。

- [一个QQ空间爬虫项目](https://github.com/wwwpf/QzoneExporter)

- [QQ空间](https://qzone.qq.com/) 网页显示本地数据时使用的样式与布局均来自于QQ空间。
