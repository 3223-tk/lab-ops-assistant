# Lab Ops Assistant · 设备维修知识库与工单协同平台

面向车间设备组的业务系统 + AI 问答助手。后端 FastAPI，数据库 MySQL 8.4，
前端 Vue3；RAG 检索链路手写实现（不用 LangChain），自带评测闭环。

> 一句话价值：把设备台账、维修记录、点检规范做成可问答的知识库，
> 问"这台主轴异响谁修的"，能从原始文档里找依据并标注出处。

## 效果：v1 → v2 的检索优化

同一份 12 题评测集、同一个 K=3、同一套指标，只换检索策略：

| 指标 | v1 baseline | v2 优化后 |
| --- | --- | --- |
| hard 组 Recall@1 | 0.25 | **1.00** |
| hard 组 Recall@3 | 0.50 | **1.00** |
| overall Recall@1 | 0.625 | **1.00** |
| 拒答正确率 | 1.00 | 1.00 |

优化手段：查询改写（术语映射）+ 粗排 Top50 → 重排 → 来源权重。
详细数据与单案例诊断见 `eval/report.json` / `eval/report_v2.json`。

## 技术栈

FastAPI · MySQL 8.4 (InnoDB) · SQLAlchemy + PyMySQL · Vue3 + Vite
· 手写 RAG（中文 bigram 倒排 + IDF + 重排）· pytest · 智谱 GLM API

## 快速开始

```bash
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --app-dir . --host 127.0.0.1 --port 8000
```

打开 http://127.0.0.1:8000/docs 直接调试全部接口。

## 接口速览

- `/health` 健康检查
- `/devices`、`/orders` 设备与工单 CRUD
- `/ask?version=v2` 文档问答（v1/v2 可切换对比）

## 项目结构

```
backend/app/   后端接口与 RAG 核心
sql/           建表脚本与索引实验
data/docs/     知识库原始文档
eval/          评测集、报告与召回诊断脚本
tests/         pytest 用例
frontend/      Vue3 前端页面
```

## 说明

数据库口令与大模型 API Key 均通过 `.env` 注入，未纳入版本管理。
