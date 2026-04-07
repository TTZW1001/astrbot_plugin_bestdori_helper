# Bestdori 查询助手

<div align="center">
  <img src="logo.png" alt="Bestdori 查询助手 Logo" width="180" />
</div>

<div align="center">

一个给 AstrBot 使用的 Bestdori 数据查询插件。

[![AstrBot](https://img.shields.io/badge/AstrBot-Plugin-orange)](https://github.com/AstrBotDevs/AstrBot)
[![Python](https://img.shields.io/badge/Python-3.10%2B-blue)](https://www.python.org/)
[![Bestdori API](https://img.shields.io/badge/Bestdori-API-2ea44f)](https://github.com/WindowsSov8forUs/bestdori-api)

</div>

## 项目简介

本插件基于 [WindowsSov8forUs/bestdori-api](https://github.com/WindowsSov8forUs/bestdori-api) 开发，用于在 AstrBot 中查询 BanG Dream! 相关的公开数据。

当前支持：

- 角色查询
- 卡牌查询
- 活动查询
- 歌曲查询
- 漫画查询

## 命令

> 说明：是否需要输入 `/bd`，取决于你自己的 AstrBot 命令前缀设置。
>
> 如果你的环境允许直接触发命令，可以直接输入 `bd ...`。
> 如果你的环境要求带前缀，就使用 `/bd ...`。

- `bd 帮助`
- `bd 角色 [cn/jp] <ID>`
- `bd 卡牌 [cn/jp] <ID>`
- `bd 活动 [cn/jp] <ID>`
- `bd 歌曲 [cn/jp] <ID>`
- `bd 漫画 [cn/jp] <ID>`

## 使用示例

```text
bd 帮助
bd 角色 jp 11
bd 卡牌 cn 947
bd 活动 jp 258
bd 歌曲 cn 77
bd 漫画 cn 77
```

如果你的 AstrBot 配置要求 `/` 前缀，也可以写成：

```text
/bd 帮助
/bd 角色 jp 11
/bd 卡牌 cn 947
```

## 说明

- 默认服务器是 `cn`
- 目前支持的服务器只有 `cn` 和 `jp`
- 如果某个字段显示 `未知`，通常表示 Bestdori 原始数据里没有这个字段，或者该字段目前没有稳定可映射的内容
- 歌曲会发送封面图和音源链接
- 漫画会发送原图

## 依赖

- 当前版本不需要额外的第三方 Python 依赖

## 开发说明

这个插件主要由我本人在 AstrBot 实际环境里边写边调试完成，开发过程中使用了 Codex 协助。
也是第一次系统性做这类插件，所以代码和文档里如果还有不够优雅、描述不够清晰或者有遗漏的地方，欢迎直接提 Issue。

## 免责声明

- 本插件仅用于查询 Bestdori 的公开数据。
- 数据来源于 Bestdori 及其相关公开接口，插件作者不对第三方数据的完整性、准确性或可用性作保证。
- 本插件为个人兴趣项目，不代表 AstrBot 官方立场，也不代表 Bestdori 官方立场。
- 使用前请自行确认你所处环境的网络、平台规则和相关许可要求。
- 本插件仅作为个人 Bot 接入，如要更好查看邦多利相关数据，强烈建议使用茨菇机器人 **@Tsugu**

## 致谢

- [AstrBot](https://github.com/AstrBotDevs/AstrBot)
- [WindowsSov8forUs/bestdori-api](https://github.com/WindowsSov8forUs/bestdori-api)
