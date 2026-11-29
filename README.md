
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

## ⌨️ 配置

请前往插件配置面板进行配置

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

## 👥 贡献指南

- 🌟 Star 这个项目！（点右上角的星星，感谢支持！）
- 🐛 提交 Issue 报告问题
- 💡 提出新功能建议
- 🔧 提交 Pull Request 改进代码

## 📌 注意事项

- 想第一时间得到反馈的可以来作者的插件反馈群（QQ群）：460973561（不点star不给进）

## 🤝 鸣谢

- 部分代码参考了[CampuxBot项目](https://github.com/idoknow/CampuxBot)

- [QQ 空间爬虫之爬取说说](https://kylingit.com/blog/qq-空间爬虫之爬取说说/)
  感谢这篇博客提供的思路。

- [一个QQ空间爬虫项目](https://github.com/wwwpf/QzoneExporter)

- [QQ空间](https://qzone.qq.com/) 网页显示本地数据时使用的样式与布局均来自于QQ空间。
