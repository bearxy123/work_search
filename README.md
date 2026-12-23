# 求职匹配工作台

简历 × 岗位自动匹配。抓 BOSS 直聘 + 猎聘的岗位，按你的简历逐条打分，输出「投递清单 + 缺口技能 + 简历改写建议 + 招呼话术」。
打分之后在看板上逐条过：**待评估区 → 勾「满意」进投递区**，所有决策实时写进 `data\投递台账.xlsx`（Excel 就是你的数据库）。

方案与反爬机制说明见 **[PLAN.md](PLAN.md)**。

---

## 一、准备（一次性）

依赖已经装好（`.venv`）。换机器时用：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

本机需要 Chrome 或 Edge（脚本会复用它的真实指纹和登录态）。

> 敲命令不必写 `.venv` 路径：`run.py` 会自己切到项目自带的 `.venv` 解释器。
> 直接用 `python run.py serve` 就行（前提是 `.venv` 已经装好依赖）。

## 二、跑起来

```powershell
cd C:\path\to\job-interview

# 1. 解析简历（把 docx/pdf/txt 放到 data\resume\ 下，或指定路径）
.\.venv\Scripts\python.exe run.py resume
.\.venv\Scripts\python.exe run.py resume --file "D:\我的简历.docx"

# 2. 登录 BOSS（只有它必须登录；猎聘故意不登录，登录态反而会被检测）
.\.venv\Scripts\python.exe run.py login --site boss
.\.venv\Scripts\python.exe run.py check          # 确认登录态
.\.venv\Scripts\python.exe run.py check --wait 120   # 没登录就先等，扫完自动检测

# 3. 抓岗位（默认按城市优先级预算轮转：武汉 → 武汉周边 → 长沙/合肥/南昌 → 深圳/上海/珠海/广州/南京/杭州）
.\.venv\Scripts\python.exe run.py collect --dry-run     # 先看今天的采集计划，不启动浏览器
.\.venv\Scripts\python.exe run.py collect               # 按计划抓（受每日页数上限保护）
# 也可以显式指定（不写 --city 默认只抓 T1 武汉）：
.\.venv\Scripts\python.exe run.py collect --site boss   --keyword "系统集成" --city 武汉 --pages 1
.\.venv\Scripts\python.exe run.py collect --site liepin --keyword "系统集成" --pages 1

# 4. 补 JD 正文（只有抓到 JD 正文的岗位才会参与匹配、进 Excel、上看板）
.\.venv\Scripts\python.exe run.py enrich                # 补全部缺口（受每站每日 100 条 + 控频约束）
.\.venv\Scripts\python.exe run.py enrich --max 30       # 或只补前 30 条

# 5. 打分 + 出报告（没有 JD 的岗位自动跳过）
.\.venv\Scripts\python.exe run.py match
.\.venv\Scripts\python.exe run.py report --top 15

# 6. 看市场画像（哪些技能被高频要求、你的缺口排行、薪资分布）
.\.venv\Scripts\python.exe run.py analyze

# 7. 打开看板开始逐条评估（勾选会直接写 Excel 台账）
.\.venv\Scripts\python.exe run.py serve
```

产出在 `data\exports\`：`匹配报告_最新.md` + `岗位匹配明细_*.xlsx`（三个页签：岗位明细 / 技能画像 / 薪资分布）。
决策账本在 `data\投递台账.xlsx`。

## 三、看板怎么用（每天就干这一件事）

`run.py serve` 会起一个只监听本机的服务并自动打开 `http://127.0.0.1:8765/`。

1. **待评估区**：默认按匹配分从高到低，一页 50 条。逐条看 JD，然后点：
   - 「✓ 满意 · 投递」→ 进投递区，自动记投递时间；
   - 「✕ 不合适」→ 进「已淘汰」，随手点错还能恢复；
   - 也可以勾多条 → 批量放进投递区 / 批量标记不合适。
2. **投递区**：勾了满意的都在这里。去 BOSS/猎聘 手动打招呼后，把「反馈」改成 `已投递`，
   有回复改 `已回复`，约上面改 `面试中`，挂了改 `已拒绝`。备注写 HR 名字、约面时间、谈到的薪资。
3. **Excel 双向同步**：每次勾选立刻落盘到 `data\投递台账.xlsx`；你也可以直接用 Excel 打开它改状态/备注，
   保存后刷新网页就同步。台账正被 Excel 占用时网页会提示「请先关闭 Excel」，不会写坏文件。
4. **离线兜底**：直接双击 `求职匹配看板.html` 也能看（勾选暂存浏览器，可「导出台账」成 CSV）。

> 台账里的「岗位ID」列是主键，程序靠它回写，别改；其它列随便调顺序都行。

## 四、命令清单

| 命令 | 作用 |
|---|---|
| `init` | 建目录和数据库 |
| `resume [--file]` | 解析简历 → `data/resume.json` |
| `login [--site boss\|liepin]` | 打开登录页（BOSS 需要；猎聘可选，不建议） |
| `open [--site]` | 只把登录页开在真实浏览器里，登录动作全交给你 |
| `check [--site] [--wait 秒]` | 只读检查登录态，不打断你正在扫码的页面 |
| `verify [--site]` | 手动过安全验证（被风控时用这个） |
| `probe [--site] [--headless]` | 诊断站点结构，现场存 `data/probe/` |
| `collect [--site] [--keyword ...] [--city ...] [--pages N] [--dry-run]` | 抓岗位列表：不带参数=按城市优先级预算轮转；带 `--keyword/--city/--pages`=显式模式；`--dry-run` 只看计划 |
| `enrich [--max N] [--site ...]` | 补抓 JD 正文（≥ `jd.min_length` 才入库；逐条慢速 + 批次长停顿 + 每日限额 + 风控即停冷却） |
| `match` | 简历 × 岗位打分，写 `scores` 表 |
| `report [--top N] [--min-score S] [--include-demo]` | 输出 Markdown + Excel |
| `analyze` | 市场画像（技能/薪资/经验分布） |
| `status` | 库里有多少岗位、今天抓了几页、是否冷却中 |
| `serve [--port 8765] [--no-open]` | 起看板服务：待评估区/投递区勾选直接写 Excel 台账 |
| `ledger` | 看台账里各状态、各反馈的条数（不开服务） |
| `demo` | 写入 6 条演示岗位，验证流程用 |

## 五、配置（`config.yaml`）

- `profile`：目标岗位名、期望城市、期望月薪、学历——**改这里影响所有打分**
- `search.keywords`：搜索关键词（默认 运维 / 实施 / 系统集成 / 智算 / 服务器）；也可以直接在看板右上「搜索关键词」里增删保存，会写回 config.yaml
- `search.city_plan` / `search.tier_daily_pages`：城市优先级计划（T1 武汉 → T2 武汉周边 → T3 长沙/合肥/南昌 → T4 深圳/上海/珠海/广州/南京/杭州）与每站每天各 tier 的页数预算
- `jd.min_length`：JD 准入门槛（默认 60 字），不到门槛的岗位不匹配、不进 Excel、不上看板
- `match.city_tier_scores` / `strict_city_scope`：城市分级得分与范围外过滤
- `collector`：每日页数上限（默认 15）、翻页间隔（3~7.5s）、冷却时长（30min）
- `collector.enrich`：补抓 JD 的每日限额（默认 100/站）、逐条间隔、批次停顿
- `collector.profiles`：两站各自的端口与 profile 目录（BOSS 9222 要登录，猎聘 9333 故意不登录）
- `collector.block_scripts_by_site`：按站点拦掉风控检测脚本，**猎聘必须留着**（删掉页面会自己跳空白）
- `match.weights`：七个维度的权重，改完重跑 `match` 立即生效

## 六、目录

```
job-interview/
├─ config.yaml              # 所有可调项（关键词 / 城市计划 / 薪资 / 权重 / 控频）
├─ PLAN.md                  # 方案 / 反爬机制 / 分阶段计划与实绩
├─ README.md                # 使用说明与代码逻辑
├─ requirements.txt
├─ run.py                   # 统一入口（自动切到 .venv）
├─ 求职匹配看板.html         # 静态导出（tools/build_site.py 生成，离线可看）
├─ src/jobmatch/
│  ├─ cli.py                # 子命令编排：collect / enrich / match / report / serve ...
│  ├─ config.py             # 读取 config.yaml、关键词写回
│  ├─ browser.py            # 浏览器与 CDP 会话、登录等待、验证码处理
│  ├─ cities.py             # 城市优先级计划与城市分
│  ├─ jd.py                 # JD 门槛、Job 构建、JD 技能抽取
│  ├─ db.py                 # SQLite（jobs / scores / runs）、增量写入、冷却
│  ├─ collectors/boss.py    # BOSS：原生 CDP + 页面内接口 fetch + 详情抓取
│  ├─ collectors/liepin.py  # 猎聘：三通道解析（语义锚点/通用兜底/内嵌 JSON）
│  ├─ resume.py             # 简历读取 + 技能画像 + 年限推算
│  ├─ skills.py             # 技能词典（要提升准确率就补这里）
│  ├─ match.py              # 七维加权打分 + 建议 + 话术
│  ├─ report.py             # Markdown / Excel / 市场画像
│  ├─ site.py               # 页面数据装配（岗位 + 分数 + 台账状态）
│  ├─ ledger.py             # Excel 台账读写（原子写、占用检测、下拉校验）
│  ├─ server.py             # 本地服务 /api/jobs /api/keywords /api/mark /api/bulk
│  ├─ textutil.py           # 薪资/年限/学历/城市文本解析工具
│  └─ __init__.py
├─ web/template.html        # 看板前端（待评估区 / 投递区 / 概览 / 技能缺口 / 搜索关键词）
├─ tools/build_site.py      # 导出静态看板
├─ tools/check_site.py      # 端到端冒烟：浏览器勾选 → 验 Excel 台账
├─ tests/fixtures/          # 占位示例简历（验证流程用，不是你的简历）
└─ data/                    # 简历、数据库、报告、台账、诊断快照、日志（不进 git）
```

## 七、常见问题

**看板点了没反应 / 顶部显示「离线模式」**：没起服务。跑 `python run.py serve`，用 `http://127.0.0.1:8765/` 打开；直接双击 html 时没有写文件的权限，勾选只会暂存在浏览器里。

**提示「台账文件正被其他程序占用」**：Excel 还开着 `data\投递台账.xlsx`，关掉再点一次。台账在你关 Excel 之前不会被改动，不会损坏。

**在 Excel 里改了状态，网页没变**：网页刷新一下（F5）即可，服务每次请求都会重读台账。

**抓 BOSS 报 `code=7`**：没登录或登录过期。跑 `python run.py login --site boss`，扫完码自动继续。

**报 `code=31/35/37` 或猎聘弹「行为异常」**：触发风控。先把弹出的窗口点一下「点击验证」，或跑 `python run.py verify`；之后程序会冷却 30 分钟，别硬刷。当天改用 BOSS 手机 App 手动投。

**薪资抓不到 / 显示异常**：BOSS 走接口取 `salaryDesc` 明文，正常不会错；标了「薪资未解析」的多是「面议」岗位。

**猎聘返回一堆外地岗位**：城市码必须 `city` + `dq` 同时传（已在代码里处理），如果还不对，改 `config.yaml` 的 `city_code_liepin`，用 `python run.py probe --site liepin` 看清单页实际返回。

**猎聘页面打开 1 秒后变空白页**：这是猎聘的 `lp-security` 检测到自动化后把页面自己跳去 `about:blank`。确认 `config.yaml` 里 `block_scripts_by_site.liepin` 没被删；另外**不要登录猎聘**，登录态会让检测更严。

**报告里分数都集中在 55-60**：这批岗位还没抓到 JD 正文，只按标题+标签算的。跑 `python run.py enrich --max 30` 后再 `match`。

**看板/Excel 里岗位少了很多**：没抓到 JD 正文（不足 `jd.min_length` 字）的岗位按规则暂不参与匹配、不进 Excel、不上看板。跑 `python run.py enrich` 补抓后会自动出现；看板待评估区顶部会显示「已隐藏 N 条无 JD」。

**猎聘搜不到武汉周边小城市**：猎聘对多数地市没有独立城市码，`city_plan` 里这些城市的 `liepin` 留空（该站自动跳过、预算顺延给后面的 tier），BOSS 侧照常覆盖。

**为什么我今天只抓到这几个城市**：`collect` 默认按 `search.city_plan` 的 tier 预算轮转（每站每天合计 15 页），同一 tier 内最久没抓过的城市/关键词优先，不会为了多覆盖城市突破风控安全线；想看当天安排跑 `python run.py collect --dry-run`。

**公司名是空的**：猎聘部分岗位匿名（显示「某 XX 公司」），属正常；BOSS 走接口一般有 `brandName`。

**想抓更多站点**：加一个 `collectors/xxx.py`，实现 `ensure_login / collect / fetch_detail` 三个函数，产出 `Job` 即可，其余层不用改。若该站也有前端风控脚本，把它加进 `config.yaml` 的 `block_scripts_by_site` 即可，不用改代码。

---

## 八、怎么改：关键词 / 地点 / 薪资 / 匹配条件

所有规则都在 `config.yaml`，**改完不需要改代码**。改完用 `run.py` 跑对应的命令即可生效。下表先给结论：

| 想改什么 | 改哪个配置 | 什么时候生效 / 要重跑什么 |
|---|---|---|
| 搜索关键词 | `search.keywords` | 下一次 `collect` 生效；不影响已抓岗位的 JD 和匹配 |
| 采集/匹配的求职范围、城市优先级 | `search.city_plan`、`profile.acceptable_remote` | 下一次 `collect` / `enrich` / `match` 生效 |
| 各城市每天抓多少页 | `search.tier_daily_pages` | 下一次 `collect` 的 `--dry-run` 就能看到新计划 |
| 期望薪资、最低薪资 | `profile.expected_monthly_salary`、`profile.min_monthly_salary` | 重跑 `run.py match` + `report` 生效（不用重抓） |
| 目标岗位名（标题匹配） | `profile.target_titles` | 重跑 `run.py match` + `report` |
| 城市打分高低 / 要不要严格限定范围 | `match.city_tier_scores`、`match.city_out_of_scope_score`、`match.strict_city_scope` | 重跑 `run.py match` + `report` |
| 七个维度权重、最低推荐分 | `match.weights`、`match.min_score` | 重跑 `run.py match` + `report` |
| 岗位名/公司名黑名单 | `match.exclude_title_keywords`、`match.exclude_company_keywords` | 重跑 `run.py match` + `report` |
| 无 JD 是否准入 | `jd.min_length` | 下一次 `enrich` / `match` / `report` 生效 |

### 8.1 改搜索关键词

两种方式任选：

1. **看板里改（推荐）**：`run.py serve` 打开 `http://127.0.0.1:8765/` → 右上角「搜索关键词」页 → 增删关键词 → 点保存。保存会直接写回 `config.yaml` 的 `search.keywords`，最多 30 个。
2. **直接改 `config.yaml`**：

```yaml
search:
  keywords:
    - "运维"
    - "实施"
    - "系统集成"
    - "智算"
    - "服务器"
```

注意事项：
- 这里只决定**去 BOSS/猎聘搜什么词**，每个词会单独搜、结果按岗位去重；它不直接给岗位打分。
- 已经抓过的岗位不会因为改关键词重复入库/重复展示（`collect` 是增量的，已有 uid 一律跳过）。
- 如果想让「岗位标题匹配分」也偏向某个方向，改 `profile.target_titles`（见 8.4），不要只改关键词。

### 8.2 改求职地点、城市优先级

**真正控制采集范围和匹配范围的是 `search.city_plan`，不是 `profile.cities`。**
`profile.cities` 目前只用于报告抬头展示；要新增/删除/调整城市，请改 `search.city_plan`：

```yaml
search:
  city_plan:
    - { name: "武汉", tier: 1, boss: "101200100", liepin: "170020" }
    - { name: "鄂州", tier: 2, boss: "101200300", liepin: "" }
    # ... 武汉周边 ...
    - { name: "长沙", tier: 3, boss: "101250100", liepin: "180020" }
    - { name: "合肥", tier: 3, boss: "101220100", liepin: "080020" }
    - { name: "南昌", tier: 3, boss: "101240100", liepin: "" }
    - { name: "深圳", tier: 4, boss: "101280600", liepin: "050090" }
    # ...
```

字段说明：
- `tier`：优先级，越小越优先。当前 `T1=武汉`、`T2=武汉周边`、`T3=长沙/合肥/南昌`、`T4=深圳/上海/珠海/广州/南京/杭州`；**这个序号也直接决定匹配分里的城市档位分**。
- `boss` / `liepin`：该城市在两站的搜索城市码。某站留空 `""` 表示该站跳过这个城市（猎聘很多武汉周边小城市没有独立城市码，所以留空）。
- 想加一个新城市：在 `city_plan` 加一行，填 `name`、`tier` 和对应站点的城市码；不知道城市码时可以先在对应网站搜一次看 URL 里的 `city=` 参数（BOSS）或 `dq=`（猎聘），或跑 `run.py probe --site boss` / `--site liepin` 对照。

每个 tier 每天的页数预算在：

```yaml
search:
  tier_daily_pages: [5, 4, 3, 3]   # 依次对应 T1/T2/T3/T4，每天合计不要超过 collector.daily_page_limit
```

- 默认 `collect` 会按 tier 从 T1 开始分配：同一 tier 内按「最久没抓过的城市+关键词」优先，每个任务只抓 1 页；某个 tier 没有可用城市（例如猎聘 T2 全空）时预算顺延给下一个 tier。
- 某站每天最多页数由 `collector.daily_page_limit`（默认 15）兜底，不管 tier 预算怎么配都不会超过它。
- 只想临时抓某个城市/关键词（不按计划轮转）：

```powershell
python run.py collect --site boss --keyword "运维" --city 武汉 --pages 1
python run.py collect --site liepin --keyword "智算" --city 合肥 --pages 2
```

匹配侧的城市规则：

```yaml
profile:
  acceptable_remote: true        # 城市范围外但 JD/城市写着「远程」的岗位也算在范围内
match:
  city_tier_scores: [1.0, 0.9, 0.78, 0.66]   # T1/T2/T3/T4 的城市维度分
  city_out_of_scope_score: 0.2               # 范围外城市的城市维度分
  strict_city_scope: true                    # true=范围外且非远程的岗位直接跳过，不参与匹配/报告
```

> 重点：**只改 `profile.cities` 不会改变筛选范围**；要改范围请改 `search.city_plan`（必要时改 `match.strict_city_scope` / `city_tier_scores`）。

### 8.3 改期望薪资

```yaml
profile:
  expected_monthly_salary: 18    # 期望月薪，单位 K
  min_monthly_salary: 13         # 当前版本仅保留在配置里，未参与打分/硬过滤
match:
  weights:
    salary: 0.06                 # 薪资维度在总分里的权重（7 个权重之和通常保持 1.0）
```

当前薪资维度 `match.py → _salary_score()` 的算法（不需要重抓岗位，重跑 `match` 即可）：
- 岗位薪资未解析（面议 / 字体加密失败）：给中性分 `0.6`，并在 flags 里标「薪资未解析」；
- 期望薪资落在 `[岗位下限 × 0.8, 岗位上限]` 区间内：`1.0`；
- 期望薪资高于岗位上限：`max(0, 1 - (期望 - 上限) / 期望 × 1.4)`，差距越大分越低；
- 期望薪资低于岗位下限 × 0.8（岗位给得比期望高）：`0.9`。

另外，报告建议区会在「岗位上限 < 期望薪资」时提示“可作为保底或练手面试”。
> 注意：`min_monthly_salary` 目前只是配置预留项，代码里**没有**做“低于最低薪资直接淘汰”的硬过滤。如需要硬过滤（例如低于 13K 直接不进报告），需要在 `match.py` 的 `score_job` 或 `cli.py` 的 `cmd_match` 增加过滤逻辑，属于代码改动，改前建议先在 `PLAN.md` 写设计。

### 8.4 改目标岗位名、学历/年限、排除词

```yaml
profile:
  target_titles:                 # 影响标题匹配分 title（以及招呼话术）
    - "系统集成工程师"
    - "交付工程师"
    - "实施工程师"
    - "售前工程师"
    - "解决方案工程师"
    - "HPC工程师"
    - "智算平台工程师"
    - "技术支持工程师"
    - "测试工程师"
  degree: "本科"                 # 学历匹配
  years_experience: null         # null = 从 data/resume.json 自动推断；也可写死数字
  current_city: "武汉"           # 兼容旧配置/城市计划兜底，优先以 city_plan 为准
```

```yaml
match:
  exclude_title_keywords:        # 岗位标题包含这些词直接过滤（不评分、不进报告）
    - "实习生"
    - "兼职"
    - "销售"
    - "客服"
    - "猎头"
  exclude_company_keywords:      # 公司名包含这些词时总分 ×0.55 并打标
    - "外包"
    - "驻场"
    - "人力资源"
    - "人才服务"
    - "派遣"
    - "劳务"
  min_score: 55                  # 报告里低于这个分不进入推荐列表（match 仍会打分入库）
```

### 8.5 改匹配权重 / 学历经验规则

```yaml
match:
  weights:
    skills: 0.40       # 技能覆盖率（JD 技能在简历里的覆盖，必备项加权）
    semantic: 0.20     # 简历原文 vs JD 语义相似度（TF-IDF 余弦）
    title: 0.12        # 岗位名 vs target_titles
    experience: 0.12   # 年限匹配
    education: 0.06    # 学历匹配
    salary: 0.06       # 薪资匹配
    city: 0.04         # 城市分级匹配
```

- 7 个维度加权求和后乘 100 得到总分；`weights` 建议保持相加为 1.0，否则总分尺度会变。
- 技能词典在 `src/jobmatch/skills.py`（想提升技能识别准确率补这里）；JD 必备/加分切分在 `src/jobmatch/jd.py`。
- 改完统一跑：

```powershell
python run.py match
python run.py report --top 15
python tools/build_site.py
```

看板服务如果开着，刷新页面就能看到新分数（`serve` 每次请求都会重新 `load_config()` / 读库 / 读台账，不用重启）。

### 8.6 JD 准入门槛

```yaml
jd:
  min_length: 60     # JD 正文少于 60 字 = 没抓到有效 JD
```

低于门槛的岗位：`enrich` 不写入、`match` 跳过、`report`/Excel 不包含、看板隐藏（顶部会显示「已隐藏 N 条无 JD」）。这是当前项目的核心口径：**没有 JD 的岗位不生成到 Excel**。

---

## 九、代码调用逻辑（从命令到数据流）

### 9.1 总体链路

```text
run.py
  └─ 自动切到项目 .venv，把 src/ 加入 sys.path
      └─ jobmatch.cli.main()  （argparse 子命令 → cmd_xxx）
          ├─ resume   → jobmatch.resume      → data/resume.json
          ├─ collect  → jobmatch.browser.Session
          │             └─ collectors.boss / collectors.liepin.collect()
          │                 └─ db.insert_new_jobs()  （只插新岗位，增量）
          ├─ enrich   → cli.pick_enrich_jobs()
          │             └─ Session → collectors.*.fetch_detail()
          │                 └─ 正文 ≥ jd.min_length → db.upsert_jobs() 回填 JD
          ├─ match    → db.load_jobs() → 标题过滤 / JD 门禁 / 城市范围过滤
          │             └─ match.score_job() → db.save_score()
          ├─ report   → db.load_scored() → report.market_analysis / render_markdown / write_excel
          │             └─ data/exports/匹配报告_*.md + 岗位匹配明细_*.xlsx
          ├─ serve    → server.py（本地 HTTP 127.0.0.1:8765）
          │             ├─ GET  /            → site.build_payload() + web/template.html
          │             ├─ GET  /api/jobs    → site.build_payload()
          │             ├─ GET/POST /api/keywords → 读写 config.yaml 的 search.keywords
          │             └─ POST /api/mark | /api/bulk → ledger.py 原子写 data/投递台账.xlsx
          └─ status / ledger / analyze / check / login / verify / probe（辅助命令）
```

### 9.2 各模块职责

| 文件 | 作用 | 关键点 |
|---|---|---|
| `run.py` | 统一入口 | 用错 Python 时自动带参数重启到 `.venv\Scripts\python.exe`；再调用 `jobmatch.cli.main` |
| `src/jobmatch/cli.py` | 所有子命令的实现 | `cmd_collect` / `cmd_enrich` / `cmd_match` / `cmd_report` / `cmd_serve` 等；也是业务编排层 |
| `src/jobmatch/config.py` | 读/写配置 | `load_config()` 把默认配置与 `config.yaml` 合并；`save_keywords()` 只改 `search.keywords` 并保留注释 |
| `src/jobmatch/browser.py` | 浏览器与反爬基础设施 | 启动/复用独立 Chrome profile；BOSS 用原生 CDP `RawCDP`（不走 Playwright，避免被检测后跳 `about:blank`）；猎聘用 Playwright `connect_over_cdp` + 按站点拦截风控脚本；封装 `goto / js / fetch_json / settle / is_challenge / pass_challenge` |
| `src/jobmatch/collectors/boss.py` | BOSS 采集器 | `ensure_login`：页面登录入口 + `geek_zp_token` 判断登录，未登录弹扫码；`collect`：页面内 `fetch_json` 调列表接口，增量由 cli 做；`fetch_detail`：先详情接口再详情页 DOM 兜底；`code=31/35/37` 会导航回 HTML 搜索页显示验证 UI 并由 `_open_verify_page` 等待人工通过 |
| `src/jobmatch/collectors/liepin.py` | 猎聘采集器 | 三通道解析（语义锚点 / 通用兜底 / 内嵌 JSON）；不登录、拦截 `lp-security` 等检测脚本；`fetch_detail` 支持验证重试 |
| `src/jobmatch/collectors/base.py` | 采集器公共定义 | `Blocked` 异常、`deep_find` / `deep_find_list` 等兼容解析工具 |
| `src/jobmatch/cities.py` | 城市优先级计划 | `city_plan()`、`tier_budgets()`、`city_in_scope()`、`city_score()`、`match_city()`；采集任务生成和匹配城市分都走它 |
| `src/jobmatch/db.py` | SQLite 数据层 | 表 `jobs`（岗位 + JD + raw）、`scores`（七维分/建议/话术）、`runs`（采集/补 JD 日志）；`insert_new_jobs` 只插新、`upsert_jobs` 回填 JD、`log_run/log_enrich` 记今日页数和 JD 额度、冷却文件 `data/.cooldown.json` |
| `src/jobmatch/jd.py` | JD 门槛与解析 | `is_jd_ready()` 判断正文 ≥ `jd.min_length`；`build_job()` 把站点原始岗位转 `Job`；`jd_skills()` 抽取 JD 技能 |
| `src/jobmatch/resume.py` | 简历解析 | 读 docx/pdf/txt → `data/resume.json`（技能、年限、原文） |
| `src/jobmatch/skills.py` | 技能词典 | 技能同义词/归类，影响技能匹配分 |
| `src/jobmatch/match.py` | 匹配打分核心 | `score_job()`：技能/语义/标题/年限/学历/薪资/城市 7 维加权 + 公司名降权 + 建议/招呼话术；`excluded_by_title` / `excluded_by_city` 过滤 |
| `src/jobmatch/report.py` | 报告输出 | `market_analysis()` 技能/薪资画像；`render_markdown()` / `write_excel()` 产出 md + 3 页签 xlsx |
| `src/jobmatch/site.py` | 看板数据装配 | `build_payload()` 合并岗位 + 分数 + 台账状态，过滤无 JD 岗位；`render_html()` 注入模板 |
| `src/jobmatch/server.py` | 本地看板服务 | `ThreadingHTTPServer` + 简易路由；`/api/mark`、`/api/bulk` 调 `ledger.py` 写台账；`/api/keywords` 读写关键词 |
| `src/jobmatch/ledger.py` | Excel 台账读写 | `data/投递台账.xlsx` 原子写、检测文件被 Excel 占用、维护「待评估 / 投递区 / 已淘汰」和反馈字段 |
| `web/template.html` | 看板前端 | 待评估区 / 投递区 / 概览 / 技能缺口 / 搜索关键词 五个页签 |
| `tools/build_site.py` | 导出静态看板 | 调 `site.build_payload()` + `render_html()` 生成 `求职匹配看板.html` |
| `data/` | 运行数据 | `jobs.db`、`resume.json`、`投递台账.xlsx`、`exports/`（报告与 Excel）、`probe/`（诊断快照）、日志 |

### 9.3 采集 `collect` 的调用顺序

1. `run.py collect` → `cli.main()` → `cmd_collect(args)`；
2. `cmd_collect` 读取 `config.yaml`，确定 `keywords`（`--keyword` 优先，否则 `search.keywords`）和 `sites`（`--site`，默认单站或 `all` 两站）；
3. **显式模式**（带 `--keyword/--city/--pages` 任一）：解析城市（不传 `--city` 默认取 tier 最小的武汉），调用 `_collect_one(site, cfg, keywords, pages, city)`；
4. **默认计划模式**：算今日剩余页数 `budget = daily_page_limit - 今日已抓页数`，调用 `build_collect_plan()` 生成「(城市, 关键词, 1 页)」任务列表（按 T1→T4 预算、同 tier 最久未抓优先、缺城市码的 tier 预算顺延）→ `_collect_plan()`；
5. 两种模式都会：
   - `Session(cfg, site)` 启动或复用独立 Chrome profile；
   - `collectors.boss` / `collectors.liepin` 的 `ensure_login()` 检查登录/风控；
   - 采集器 `collect()` 逐页 `yield` 一批 `Job`；
   - CLI 用 `known = db.all_job_ids(site)` 判断增量，`fresh = 未见过的新岗位` → `db.insert_new_jobs(fresh)`；已有岗位完全不更新；显式多页时如果整页没有新岗位，立即停止翻页；
   - 每页写 `runs` 记录，页数计入今日额度；
   - 遇到 `Blocked`（验证超时/风控）→ 写日志、设置冷却 `cooldown_minutes`，当前站停止；
6. 结束。

### 9.4 补 JD `enrich` 的调用顺序

1. `cmd_enrich` → `pick_enrich_jobs(cfg, profile, max_n, site)`：
   - 取所有非演示岗位，过滤「已有有效 JD」的、标题被 `exclude_title_keywords` 排除的；
   - 过滤城市不在 `city_plan` 范围且非远程的；
   - 排序：城市 tier 优先，同 tier 内按预估匹配分降序；上次抓失败的排到同 tier 队尾；
2. 按站点取今日剩余 JD 额度 `daily_limit - details_fetched_today(site)`；冷却中的站跳过；
3. `Session` → `ensure_login` → 逐条 `fetch_detail(session, job)`；
4. 正文 `len(text) >= jd.min_length` 才 `db.upsert_jobs()` 写入并 `log_enrich(ok=True)`；否则只记失败，不写脏 JD；
5. 每条之间随机 `min_delay~max_delay`，每 `batch_size` 条长停顿 `batch_pause_min~batch_pause_max`；
6. 遇到风控 `Blocked`：设置冷却并停止本站，已成功的 JD 都已入库，下次从剩余缺口继续（断点续抓）。

### 9.5 打分 `match` 与报告 `report`

1. `cmd_match`：`db.load_jobs()` → 依次过滤「标题黑名单」「无 JD（`jd.is_jd_ready`）」「城市范围外非远程」→ 对每条调用 `match.score_job()`：
   - 技能覆盖 `skills`（40%）：JD 抽出的技能词在简历技能里的加权覆盖率；
   - 语义 `semantic`（20%）：简历全文与 JD 的 TF-IDF 余弦相似度（归一化到 1.0）；
   - 标题 `title`（12%）：岗位名与 `profile.target_titles` 的包含/相似度；
   - 年限 `experience`（12%）、学历 `education`（6%）、薪资 `salary`（6%）、城市 `city`（4%，按 `city_plan` tier 映射）；
   - 总分 ×100；公司名命中 `exclude_company_keywords` 总分 ×0.55；
   - 写 `db.save_score()`（总分、七维子分、命中/缺口技能、建议、招呼话术、标记）。
2. `cmd_report`：`db.load_scored()` → 再过滤「有 JD」「`total >= min_score`」「非演示（除非 `--include-demo`）」→ `report.market_analysis()` 生成市场画像 → `render_markdown()` 写 `data/exports/匹配报告_YYYYMMDD_HHMMSS.md`（同时更新 `匹配报告_最新.md`）→ `write_excel()` 写 `data/exports/岗位匹配明细_YYYYMMDD_HHMMSS.xlsx`（岗位明细 / 技能画像 / 薪资分布三个页签）。

### 9.6 看板 `serve` 与台账同步

1. `run.py serve` → `server.serve()` 在 `127.0.0.1:8765` 起 `ThreadingHTTPServer`（只监听本机，不对外网开放）；
2. 浏览器访问 `/`：`site.build_payload()` 从 `jobs.db` 读岗位 + 分数，从 `data/投递台账.xlsx` 读你的筛选状态，合并后渲染 `web/template.html`；
3. 你在页面点「满意 / 不合适」→ 前端 POST `/api/mark` 或 `/api/bulk` → `server` 调 `ledger.Ledger.decide()`：
   - 每次先 `led.load(force=True)` 重新读取 Excel（避免覆盖你在 Excel 里的手改）；
   - 再合并网页本次操作，原子写回 `data/投递台账.xlsx`；若 Excel 正打开占用文件会返回 409「请先关闭 Excel」；
4. 页面刷新会重新读库和台账；用 `tools/build_site.py` 可导出离线静态版 `求职匹配看板.html`；
5. 关键词页保存 → POST `/api/keywords` → `config.save_keywords()` 只改写 `config.yaml` 的 `search.keywords` 段。

### 9.7 关键状态与安全机制

- **增量**：`collect` 只插新岗位，已存在的岗位（包括你已经筛选过的）不会被重新入库/重置状态。
- **JD 门禁**：无 JD 不进匹配、不进 Excel、不上看板；看板顶部显示隐藏条数。
- **每日限额**：`collector.daily_page_limit`（每站每天列表页数）、`collector.enrich.daily_limit`（每站每天 JD 条数），计数在 `runs` 表；
- **风控冷却**：命中 `Blocked` 写入 `data/.cooldown.json`，冷却期内该站跳过；
- **BOSS 反爬**：走原生 CDP（`RawCDP`）不接 Playwright；API 用页面内 `fetch_json` 不把浏览器导航到 JSON；遇到验证会跳回 HTML 搜索页并等待人工处理；
- **猎聘反爬**：独立未登录 profile + 拦截 `block_scripts_by_site.liepin` 里的检测脚本；
- **人工介入**：登录/安全验证会弹出真实 Chrome 窗口并切到前台，扫码/点验证通过后程序自动继续，超时由 `collector.captcha_timeout` 控制（默认 180 秒）。

### 9.8 推荐每天的使用顺序（速记）

```powershell
cd C:\path\to\job-interview

python run.py status                 # 先看今天还剩多少页数/ JD 额度和冷却
python run.py collect --dry-run      # 看今天的采集计划（不启动浏览器）
python run.py collect                # 按计划增量抓岗位
python run.py enrich                 # 补抓 JD（抓到的才进入后续）
python run.py match                  # 打分
python run.py report --top 15        # 生成最新报告 + Excel
python tools/build_site.py           # 刷新静态看板（可选）
python run.py serve                  # 打开 http://127.0.0.1:8765/ 逐条筛选
```
