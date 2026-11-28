# 岩土工程勘察数据管理系统

岩土工程师、钻探技师和试验员共同管理勘察钻孔数据，记录岩土样品试验结果，核验地层分层后按勘察规范编制报告。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 项目登记 | `project_register` | 勘察项目 | 项目编号、项目名称、工程地点 |
| 钻孔记录 | `borehole_record` | 钻孔档案 | 钻孔编号、所属项目、钻孔深度 |
| 地层划分 | `stratum_layer` | 地层记录 | 所属钻孔、层序编号、层底深度 |
| 土样采集 | `soil_sample` | 土样档案 | 样品编号、取样钻孔、取样深度 |
| 室内试验 | `lab_test` | 试验记录 | 试验编号、样品编号、试验项目 |
| 原位测试 | `in_situ_test` | 测试记录 | 测试编号、测试钻孔、测试类型 |
| 岩样鉴定 | `rock_sample` | 岩样档案 | 岩样编号、取样钻孔、岩石名称 |
| 水文观测 | `groundwater_obs` | 水文记录 | 钻孔编号、初见水位、稳定水位 |
| 钻探日志 | `drilling_log` | 钻探记录 | 钻孔编号、钻进回次、进尺深度 |
| 测绘布点 | `survey_point` | 测点档案 | 测点编号、所属项目、坐标X |
| 剖面图编绘 | `profile_section` | 剖面资料 | 剖面编号、所属项目、剖面起点 |
| 承载力分析 | `bearing_capacity` | 分析结果 | 分析对象、持力层深度、承载力特征值 |
| 物探测试 | `seismic_survey` | 物探数据 | 测线编号、测试方法、测线长度 |
| 参数统计 | `parameter_stat` | 统计成果 | 统计范围、参数名称、样本数量 |
| 勘察报告 | `survey_report` | 报告编制 | 报告编号、所属项目、报告章节 |
| 质量审查 | `quality_check` | 审查记录 | 审查对象、审查类型、审查标准 |
| 仪器标定 | `equipment_calib` | 标定记录 | 仪器名称、仪器编号、标定日期 |
| 数据归档 | `data_archive` | 归档档案 | 归档对象、归档类型、数据量 |

## 约定

- 全部模块共享前端工作台和一套资源路由。各模块的业务规则位于 `backend/app/services/`。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 孔号识别与取证回执

承载力分析的“分析对象”可能是一整段文字并同时提到多口孔（正式主孔 + 辅助对照孔）。

- `app/borehole_id.py` 用词法规则提取**完整孔号**（`ZK-` 前缀 + 字母段 + 数字段），
  不再做子串包含判断，因此 `ZK-A1` 不会被 `ZK-A10` 的描述误命中；
  结合“对照/对比/参照”措辞识别辅助对照孔，无法判定唯一主孔时标记为未确认，
  原始文字完整留存，交人工核查原始依据。
- 跨模块链路（`app/cross_module.py`）的承载力分析归属**只认正式主孔**：
  辅助对照孔不能把同一份分析拉成第二个正式结果；主孔未确认的分析不自动归属任何项目。
- 承载力登记按“识别孔号 + 持力层深度 + 特征值”去重，
  同一份分析不得因孔号前缀相近被记成两条独立实测结论；
  “复核通过”即分析员对主孔的签认（`分析签认`）。

勘察报告提交校核必须关联孔号取证回执（`app/evidence_store.py`）：

| 接口 | 说明 |
| --- | --- |
| `POST /api/survey_report/{id}/actions`（动作 `提交校核`，参数 `分析记录id`） | 发起孔号取证并提交校核 |
| `POST /api/evidence/review-reply` | 校核员凭原取证单号回到原申请继续办理 |
| `GET /api/evidence` / `GET /api/evidence/{取证单号}` | 查询回执；退回重办可凭原单号查退回原因与待处理项 |

回执状态：`处理中`（待主孔登记或分析签认补齐）→ `可办理`（主孔属本项目且已签认，
可沿用原请求，无需重新交件）/ `退回重办`（主孔无法确认，或主孔归属外项目——
外工程孔拒绝作为本工程承载力依据）。
