"""求职匹配工作台 CLI。"""
from __future__ import annotations

import argparse
import random
import sys
import time
from pathlib import Path

from . import cities as citymod
from . import db, jd as jdmod, match as matchmod, report as reportmod, resume as resumemod
from .config import EXPORTS, ensure_dirs, load_config

DEMO_JOBS = [
    {
        "source": "boss", "job_id": "demo-boss-001",
        "title": "系统集成工程师（智算中心方向）", "company": "武汉某算力科技有限公司",
        "salary": "15-22K·13薪", "city": "武汉·洪山区", "experience": "3-5年", "degree": "本科",
        "tags": ["服务器", "Linux", "Kubernetes", "项目实施", "五险一金"],
        "jd": ("岗位职责：\n1. 负责智算中心服务器、存储、网络设备的方案落地与现场实施，完成上架、布线、系统安装与调试；\n"
               "2. 负责 Kubernetes 集群、Ceph 分布式存储的部署与日常运维，处理集群性能与故障问题；\n"
               "3. 负责 GPU 服务器驱动、CUDA 环境的安装配置与多机多卡联调（NCCL 带宽测试）；\n"
               "4. 输出实施文档、验收文档，配合售前完成技术方案编写与客户培训。\n"
               "任职要求：\n1. 本科及以上，计算机相关专业，3 年以上系统集成或运维交付经验；\n"
               "2. 熟悉 Linux（CentOS/麒麟）、Shell 脚本，熟悉 TCP/IP 与交换机基础配置；\n"
               "3. 熟悉 KVM/QEMU 虚拟化、Docker/Kubernetes，有 Ceph 部署经验优先；\n"
               "4. 具备良好的客户沟通能力，能接受短期出差。"),
    },
    {
        "source": "liepin", "job_id": "demo-liepin-002",
        "title": "HPC 交付工程师", "company": "某超算技术服务（武汉）有限公司",
        "salary": "18-28K", "city": "武汉·东湖高新区", "experience": "3-5年", "degree": "本科",
        "tags": ["HPC", "Slurm", "MPI", "Infiniband", "性能调优"],
        "jd": ("工作职责：\n1. 承担高性能计算集群的交付与调优，包括 Slurm 作业调度系统部署、MPI/OpenMPI 并行环境配置；\n"
               "2. 负责 InfiniBand / RoCE 高速网络调试，定位 PCIe 链路、GPU 掉卡等硬件问题；\n"
               "3. 使用 LAVA、Jenkins 搭建自动化测试流水线，输出测试用例与缺陷报告；\n"
               "4. 参与 HPC 方案编写与招投标技术支持。\n"
               "任职资格：\n1. 熟悉 Linux 内核参数调优、性能压测（stream/iperf/imb）；\n"
               "2. 熟悉 NVIDIA 驱动、CUDA 生态；了解 RISC-V 或 openEuler 者加分；\n"
               "3. 有 7x24 运维值守经验者优先；\n4. 具备良好的沟通能力与文档编写能力。"),
    },
    {
        "source": "boss", "job_id": "demo-boss-003",
        "title": "云原生运维工程师", "company": "武汉某云计算服务有限公司",
        "salary": "12-18K", "city": "武汉·江夏区", "experience": "1-3年", "degree": "大专",
        "tags": ["Kubernetes", "Docker", "Prometheus", "Jenkins"],
        "jd": ("1. 负责公司 Kubernetes 集群的日常运维、监控告警配置（Prometheus + Grafana）；\n"
               "2. 负责 CI/CD 流水线维护（GitLab CI / Jenkins），支撑业务发布；\n"
               "3. 负责 Nginx、HAProxy、Keepalived 高可用架构维护；\n"
               "4. 处理线上故障，编写运维手册。\n"
               "要求：熟悉 Linux、Docker、K8s，了解 Python 或 Shell 自动化脚本。"),
    },
    {
        "source": "liepin", "job_id": "demo-liepin-004",
        "title": "售前解决方案工程师（信创/智算）", "company": "某信息技术集团武汉分公司",
        "salary": "20-30K·14薪", "city": "武汉·武昌区", "experience": "5-10年", "degree": "本科",
        "tags": ["售前", "方案编写", "招投标", "国产化"],
        "jd": ("岗位职责：\n1. 面向政府与高校客户，负责智算/信创方案的编写与讲解，含标书技术部分撰写；\n"
               "2. 组织 POC 测试与产品选型，输出技术对比与选型建议；\n"
               "3. 配合销售完成客户拜访、需求调研与技术交流。\n"
               "任职要求：\n1. 5 年以上 IT 基础设施售前或交付经验，熟悉服务器、存储、虚拟化、信创服务器（鲲鹏/飞腾）；\n"
               "2. 熟悉 VMware、OpenStack、Kubernetes 中至少两项；\n"
               "3. 优秀的文档编写与演讲能力，能适应出差；\n"
               "4. 有大型智算中心项目经验者优先。"),
    },
    {
        "source": "boss", "job_id": "demo-boss-005",
        "title": "IT 运维工程师（驻场）", "company": "某人力资源外包服务有限公司",
        "salary": "8-12K", "city": "武汉·洪山区", "experience": "1-3年", "degree": "大专",
        "tags": ["桌面运维", "Windows", "helpdesk"],
        "jd": ("1. 负责客户现场办公电脑、打印机、网络的日常维护；\n"
               "2. 处理员工 IT 报障，维护资产台账；\n3. 配合完成机房巡检。\n"
               "要求：熟悉 Windows 系统，有桌面运维经验，服务意识好。"),
    },
    {
        "source": "liepin", "job_id": "demo-liepin-006",
        "title": "AI 平台交付工程师", "company": "某人工智能研究院（武汉）",
        "salary": "16-25K", "city": "武汉·江汉区", "experience": "3-5年", "degree": "硕士",
        "tags": ["大模型", "vLLM", "Kubernetes", "GPU"],
        "jd": ("职责：\n1. 负责大模型推理平台（vLLM/DeepSeek 等）的部署、压测与性能调优；\n"
               "2. 负责 GPU 资源池化与多机多卡训练环境搭建（NCCL、RDMA）；\n"
               "3. 与算法团队协作，完成模型上线与监控告警体系搭建。\n"
               "要求：\n1. 硕士及以上学历，计算机相关专业；\n"
               "2. 熟悉 Kubernetes、Docker、CUDA，了解分布式训练框架；\n"
               "3. 有智算平台交付经验优先。"),
    },
]


def _console():
    from rich.console import Console

    return Console(soft_wrap=True)


def cmd_init(args) -> None:
    ensure_dirs()
    cfg = load_config()
    (Path(cfg["_root"]) / "data" / "resume").mkdir(parents=True, exist_ok=True)
    with db.conn() as c:
        c.execute("SELECT 1")
    print("初始化完成：data/ 与 data/resume/ 已创建，数据库就绪。")
    print("下一步：把简历放进 data\\resume\\，然后运行  python run.py resume")


def cmd_resume(args) -> None:
    ensure_dirs()
    path = resumemod.find_resume_file(args.file)
    print(f"解析简历：{path}")
    profile = resumemod.build_profile(path)
    print(f"  字符数 {profile['chars']}｜估算工作年限 {profile['years_experience']} 年"
          f"｜学历 {profile['degree'] or '未识别'}")
    print(f"  识别技能 {len(profile['skill_names'])} 项：{'、'.join(profile['skill_names'][:18])}")
    print(f"  结构化结果已写入 data/resume.json")


def cmd_demo(args) -> None:
    ensure_dirs()
    jobs = []
    for raw in DEMO_JOBS:
        job = jdmod.build_job(raw, raw["source"], keyword="demo")
        job.is_demo = True
        job.jd = raw["jd"]
        job.tags = raw["tags"]
        job.experience = raw["experience"]
        job.degree = raw["degree"]
        job.city = raw["city"]
        jobs.append(job)
    new, upd = db.upsert_jobs(jobs)
    print(f"已写入演示岗位：新增 {new}，更新 {upd}（这些是演示数据，仅用于验证流程）")


def _collect_one(site: str, cfg: dict, keywords: list[str], pages: int,
                 city: dict | None = None) -> bool:
    """单个城市 + 关键词列表的显式采集。返回 False = 被限额/风控停止。"""
    from .browser import Session
    from .collectors import boss, liepin
    from .collectors.base import Blocked

    city_name = (city or {}).get("name") or ""
    limit = int(cfg["collector"].get("daily_page_limit", 15))
    used = db.pages_collected_today(site)
    if used >= limit:
        print(f"[skip] {site} 今日已抓 {used} 页，达到上限 {limit} 页，明天继续。")
        return False
    rem = db.cooldown_remaining(site)
    if rem:
        print(f"[skip] {site} 仍处于风控冷却期，约 {rem} 分钟后恢复。冷却期别硬刚，容易升级封号。")
        return False

    module = boss if site == "boss" else liepin
    known = db.all_job_ids(site)   # 增量：库里已有的岗位一律跳过
    with Session(cfg, site) as session:
        try:
            module.ensure_login(session, cfg, city)
        except Blocked as e:
            print(f"[blocked] {e}")
            return False
        for kw in keywords:
            todo = min(pages, limit - db.pages_collected_today(site))
            if todo <= 0:
                print(f"[skip] {site} 达到今日页数上限，停止")
                return False
            where = f"·{city_name}" if city_name else ""
            print(f"[{site}{where}] 关键词「{kw}」抓 {todo} 页（仅增量）")
            page_no = 0
            try:
                for batch in module.collect(session, cfg, kw, todo, city=city):
                    page_no += 1
                    fresh = [j for j in batch if j.uid not in known]
                    skipped = len(batch) - len(fresh)
                    new, _ = db.insert_new_jobs(fresh)
                    known.update(j.uid for j in fresh)
                    db.log_run(site, kw, 1, todo, new, "ok",
                               note=f"fresh={new} skipped={skipped}", city=city_name)
                    print(f"    新增 {new} 条" + (f"，跳过已有 {skipped} 条" if skipped else ""))
                    if not fresh:
                        print("    本页没有新岗位（增量截断），不再继续翻页")
                        break
                    if page_no < todo:
                        session.sleep()
            except Blocked as e:
                db.log_run(site, kw, page_no + 1, todo, 0, "blocked", str(e)[:200], city=city_name)
                print(f"[blocked] {e}")
                db.set_cooldown(site, int(cfg["collector"].get("cooldown_minutes", 30)))
                print(f"[cool] {site} 进入 {cfg['collector'].get('cooldown_minutes', 30)} 分钟冷却，"
                      "这段时间去 BOSS App 手动投递更安全。")
                return False
            except Exception as e:  # 网络/结构变化
                db.log_run(site, kw, page_no + 1, todo, 0, "error", str(e)[:200], city=city_name)
                print(f"[error] {site} 「{kw}」中断：{e}")
                continue
            session.sleep(3, 6)  # 换关键词之间也歇一下
    return True


def build_collect_plan(cfg: dict, site: str, keywords: list[str], budget: int) -> list[dict]:
    """生成今日采集计划：每 tier 按预算取任务，同 tier 内最久没抓过的优先。

    任务粒度 = (城市, 关键词, 1 页)。
    """
    plan = citymod.city_plan(cfg)
    budgets = citymod.tier_budgets(cfg)
    last = db.last_collected(site)
    tasks: list[dict] = []
    carry = 0  # 某 tier 没城市/没任务（如猎聘无武汉周边码）时，预算顺延给后面的 tier
    for tier in sorted({c["tier"] for c in plan}):
        quota = budgets.get(tier, 0) + carry
        if quota <= 0:
            continue
        cands = []
        for c in plan:
            if c["tier"] != tier or not c.get(site):
                continue
            for ki, kw in enumerate(keywords):
                cands.append({
                    "last": last.get((c["name"], kw), ""),
                    "order": c["order"],
                    "ki": ki,
                    "keyword": kw,
                    "city": c,
                    "tier": tier,
                })
        # 从未抓过（""）排最前；同时间按城市配置顺序，再按关键词顺序
        cands.sort(key=lambda t: (t["last"], t["order"], t["ki"]))
        picked = cands[:quota]
        carry = quota - len(picked)
        tasks.extend(picked)
    return tasks[:max(0, budget)]


def _collect_plan(site: str, cfg: dict, tasks: list[dict]) -> None:
    """按优先级计划连续采集：一个会话跑完当天任务，风控即停并冷却。"""
    from .browser import Session
    from .collectors import boss, liepin
    from .collectors.base import Blocked

    module = boss if site == "boss" else liepin
    limit = int(cfg["collector"].get("daily_page_limit", 15))
    known = db.all_job_ids(site)   # 增量：库里已有的岗位一律跳过
    with Session(cfg, site) as session:
        try:
            module.ensure_login(session, cfg, tasks[0]["city"])
        except Blocked as e:
            print(f"[blocked] {e}")
            return
        done = 0
        for i, t in enumerate(tasks, 1):
            if db.pages_collected_today(site) >= limit:
                print(f"[skip] {site} 达到今日页数上限 {limit}，停止")
                return
            c, kw = t["city"], t["keyword"]
            print(f"[{site}] ({i}/{len(tasks)}) [T{t['tier']} {c['name']}] 关键词「{kw}」第 1 页")
            page_no = 0
            try:
                for batch in module.collect(session, cfg, kw, 1, city=c):
                    page_no += 1
                    fresh = [j for j in batch if j.uid not in known]
                    skipped = len(batch) - len(fresh)
                    new, _ = db.insert_new_jobs(fresh)
                    known.update(j.uid for j in fresh)
                    db.log_run(site, kw, 1, 1, new, "ok",
                               note=f"fresh={new} skipped={skipped}", city=c["name"])
                    print(f"    新增 {new} 条" + (f"，跳过已有 {skipped} 条" if skipped else ""))
            except Blocked as e:
                db.log_run(site, kw, page_no + 1, 1, 0, "blocked", str(e)[:200], city=c["name"])
                print(f"[blocked] {e}")
                mins = int(cfg["collector"].get("cooldown_minutes", 30))
                db.set_cooldown(site, mins)
                print(f"[cool] {site} 进入 {mins} 分钟冷却，本轮停止，已抓到的都在库里。")
                return
            except Exception as e:
                db.log_run(site, kw, page_no + 1, 1, 0, "error", str(e)[:200], city=c["name"])
                print(f"[error] {site} {c['name']}「{kw}」中断：{e}")
                continue
            done += 1
            if i < len(tasks):
                session.sleep()
        print(f"[ok] {site} 今日计划完成 {done}/{len(tasks)} 个任务")


def cmd_login(args) -> None:
    cfg = load_config()
    from .browser import Session
    from .collectors import boss, liepin

    sites = ["boss", "liepin"] if args.site == "all" else [args.site]
    for site in sites:
        print(f"\n=== {site} 登录检查 ===")
        with Session(cfg, site) as session:
            try:
                (boss if site == "boss" else liepin).ensure_login(session, cfg)
                print(f"[ok] {site} 已就绪")
            except Exception as e:
                print(f"[fail] {site}: {e}")


def cmd_probe(args) -> None:
    """诊断：抓一页，把页面结构和候选接口结果落盘，便于改版后快速适配。"""
    cfg = load_config()
    if getattr(args, "headless", False):
        cfg["collector"]["headless"] = True
    from .browser import Session
    from .collectors import boss, liepin

    if args.site in ("liepin", "all"):
        with Session(cfg, "liepin") as session:
            url = liepin.search_url("系统集成", cfg["search"]["city_code_liepin"], 0)
            session.goto(url)
            session.settle(1.5, 400, 20)
            cards = session.js(liepin.CARD_JS) or []
            payload = {
                "url": session.page.url,
                "title": session.js("() => document.title"),
                "body_len": session.body_len(),
                "cards_found": len(cards),
                "cards_sample": cards[:3],
                "json_channel": session.js(liepin.JSON_JS),
                "body_head": session.js("() => (document.body.innerText || '').slice(0, 1200)"),
            }
            path = session.save_probe("probe_liepin", payload)
            print(f"[liepin] 卡片 {len(cards)} 条 / 正文 {payload['body_len']} 字，现场已保存：{path}")
    if args.site in ("boss", "all"):
        with Session(cfg, "boss") as session:
            session.goto("https://www.zhipin.com/")
            session.settle(1.5, 200, 20)
            try:
                data = session.goto_json(
                    boss._api_url(boss.LIST_API,
                                  boss._params("系统集成", cfg["search"]["city_code_boss"], 1, 30))
                )
            except Exception as e:
                data = {"error": str(e)}
            jobs = ((data.get("zpData") or {}).get("jobList") or [])
            payload = {
                "url": session.page.url,
                "api_code": data.get("code"),
                "api_message": data.get("message"),
                "res_count": (data.get("zpData") or {}).get("resCount"),
                "job_count": len(jobs),
                "first_job": jobs[0] if jobs else {},
            }
            path = session.save_probe("probe_boss", payload)
            print(f"[boss] code={data.get('code')} 岗位 {len(jobs)} 条，现场已保存：{path}")


def cmd_collect(args) -> None:
    ensure_dirs()
    cfg = load_config()
    if getattr(args, "headless", False):
        cfg["collector"]["headless"] = True
    keywords = args.keyword or cfg["search"]["keywords"]
    sites = ["boss", "liepin"] if args.site == "all" else [args.site]
    dry_run = bool(getattr(args, "dry_run", False))

    # 显式模式：带 --keyword / --city / --pages 任一参数 → 按指定参数抓（城市缺省 = T1 武汉）
    explicit = bool(args.keyword or args.city or args.pages)
    if explicit:
        pages = args.pages or int(cfg["search"]["pages"])
        plan = citymod.city_plan(cfg)
        if args.city:
            wants = [str(w).strip() for w in args.city if str(w).strip()]
            cities = [c for c in plan
                      if c["name"] in wants or any(w in c["name"] or c["name"] in w for w in wants)]
            if not cities:
                print(f"[!] 城市计划里没有：{'、'.join(wants)}；可选：{'、'.join(c['name'] for c in plan)}")
                return
        else:
            top_tier = min(c["tier"] for c in plan)
            cities = [c for c in plan if c["tier"] == top_tier]
        print(f"显式采集：关键词 {'、'.join(keywords)}｜城市 {'、'.join(c['name'] for c in cities)}"
              f"｜每词每城 {pages} 页" + ("（dry-run，不启动浏览器）" if dry_run else ""))
        if dry_run:
            return
        for site in sites:
            for i, c in enumerate(cities):
                if not c.get(site):
                    print(f"[skip] {site} 没有配置城市「{c['name']}」的城市码")
                    continue
                _collect_one(site, cfg, keywords, pages, city=c)
            if site != sites[-1]:
                print("\n[休息 20-40 秒，降低风控压力]")
                time.sleep(random.uniform(20, 40))
        return

    # 默认模式：按城市优先级预算轮转（武汉 → 武汉周边 → 长沙/合肥/南昌 → 深圳/上海/珠海/广州/南京/杭州）
    for site in sites:
        limit = int(cfg["collector"].get("daily_page_limit", 15))
        used = db.pages_collected_today(site)
        budget = limit - used
        if budget <= 0:
            print(f"[skip] {site} 今日已抓 {used}/{limit} 页，明天继续。")
            continue
        rem = db.cooldown_remaining(site)
        if rem:
            print(f"[skip] {site} 仍处于风控冷却期，约 {rem} 分钟后恢复。")
            continue
        tasks = build_collect_plan(cfg, site, keywords, budget)
        if not tasks:
            print(f"[skip] {site} 今日没有可执行的城市任务（检查 city_plan / tier_daily_pages）")
            continue
        print(f"\n=== {site} 今日采集计划：剩余 {budget} 页，共 {len(tasks)} 个任务 ===")
        for i, t in enumerate(tasks, 1):
            print(f"  {i:>2}. [T{t['tier']}] {t['city']['name']} ·「{t['keyword']}」")
        if dry_run:
            continue
        _collect_plan(site, cfg, tasks)
        if site != sites[-1]:
            print("\n[休息 20-40 秒，降低风控压力]")
            time.sleep(random.uniform(20, 40))


def pick_enrich_jobs(cfg: dict, profile: dict, max_n: int = 0,
                     site: str = "all") -> tuple[list[dict], int]:
    """挑出待补抓 JD 的岗位：非演示、无 JD/不足门槛、标题不排除、城市在求职范围内。

    排序：城市 tier 优先（T1→T4），同 tier 内按预估匹配分从高到低。
    返回 (待抓列表, 因城市范围外被跳过的条数)，不访问网络、不启动浏览器。
    """
    all_jobs = [j for j in db.load_jobs(include_demo=False) if not j["is_demo"]]
    candidates = [j for j in all_jobs
                  if not jdmod.is_jd_ready(j, cfg)
                  and not matchmod.excluded_by_title(j["title"], cfg)]
    todo = [j for j in candidates
            if citymod.city_in_scope(j.get("city") or "", j.get("jd") or "", cfg)]
    skipped_city = len(candidates) - len(todo)

    def tier_rank(j):
        hit = citymod.match_city(j.get("city") or "", cfg)
        return hit["tier"] if hit else 99

    # 曾经抓失败过的排到同 tier 队尾，避免每次都在同一批死岗位上耗额度
    missed = db.enrich_missed()

    def sort_key(j):
        return (tier_rank(j), j["job_id"] in missed,
                -matchmod.score_job(j, profile, cfg)["total"])

    todo.sort(key=sort_key)
    if max_n and max_n > 0:
        todo = todo[:max_n]
    sites = ["boss", "liepin"] if site == "all" else [site]
    return [j for j in todo if j["source"] in sites], skipped_city


def cmd_enrich(args) -> None:
    """补抓 JD 正文：只有抓到 JD 正文（≥ jd.min_length）才算数、才会写库。

    控频与反爬：每条详情随机慢速、每批长停顿、每站每日限额、命中风控立刻冷却停止；
    下一轮自动从剩余缺口继续（JD 逐条落库，可断点续抓）。
    """
    ensure_dirs()
    cfg = load_config()
    from .browser import Session
    from .collectors import boss, liepin
    from .collectors.base import Blocked
    from .db import Job as JobRec

    min_len = jdmod.jd_min_length(cfg)
    profile = resumemod.load_profile()
    todo, skipped_city = pick_enrich_jobs(cfg, profile, getattr(args, "max", 0) or 0, args.site)
    if not todo:
        print("没有需要补抓 JD 的岗位（缺口为空，或都不在求职城市范围内）")
        return
    sites = ["boss", "liepin"] if args.site == "all" else [args.site]

    ecfg = cfg["collector"].get("enrich") or {}
    daily_limit = int(ecfg.get("daily_limit", 100))
    min_delay = float(ecfg.get("min_delay", 2.5))
    max_delay = float(ecfg.get("max_delay", 6.0))
    batch_size = max(1, int(ecfg.get("batch_size", 8)))
    pause_lo = float(ecfg.get("batch_pause_min", 12))
    pause_hi = float(ecfg.get("batch_pause_max", 25))

    print(f"待补抓 JD：{len(todo)} 条（正文 ≥{min_len} 字才入库"
          + (f"；城市范围外跳过 {skipped_city} 条" if skipped_city else "") + "）")
    done = miss = 0

    for site in sites:
        subset = [j for j in todo if j["source"] == site]
        if not subset:
            continue
        rem = db.cooldown_remaining(site)
        if rem:
            print(f"[skip] {site} 仍处于风控冷却期，约 {rem} 分钟后恢复。")
            continue
        remain_today = daily_limit - db.details_fetched_today(site)
        if remain_today <= 0:
            print(f"[skip] {site} 今日详情补抓已达上限 {daily_limit} 条，明天继续。")
            continue
        subset = subset[:remain_today]
        module = boss if site == "boss" else liepin
        print(f"\n=== {site} 补抓 JD：{len(subset)} 条（今日剩余额度 {remain_today}）===")
        try:
            with Session(cfg, site) as session:
                try:
                    module.ensure_login(session, cfg)
                except Blocked as e:
                    print(f"[blocked] {e}")
                    continue
                for idx, job in enumerate(subset, 1):
                    rec = JobRec(source=job["source"], job_id=job["job_id"].split(":", 1)[1])
                    rec.url = job["url"]
                    rec.raw = job["raw"]
                    rec.title = job["title"]
                    try:
                        text = module.fetch_detail(session, rec)
                    except Blocked as e:
                        print(f"[blocked] {e}")
                        mins = int(cfg["collector"].get("cooldown_minutes", 30))
                        db.set_cooldown(site, mins)
                        print(f"[cool] {site} 进入 {mins} 分钟冷却；已补全的都已入库，"
                              "下一轮从剩余缺口继续。")
                        break
                    except Exception as e:
                        print(f"  [{idx}/{len(subset)}] 失败：{str(e)[:90]}")
                        db.log_enrich(site, job["job_id"], False, "error")
                        miss += 1
                        continue

                    text = (text or "").strip()
                    if len(text) >= min_len:
                        job["jd"] = text
                        for f in ("title", "company", "salary_text", "salary_min", "salary_max",
                                  "salary_months", "city", "experience", "degree", "tags", "keyword"):
                            setattr(rec, f, job[f])
                        rec.jd = text
                        db.upsert_jobs([rec])
                        db.log_enrich(site, job["job_id"], True, f"{len(text)}字")
                        done += 1
                        print(f"  [{idx}/{len(subset)}] ✓ {job['title'][:24]} … {len(text)} 字")
                    else:
                        db.log_enrich(site, job["job_id"], False, f"仅{len(text)}字")
                        miss += 1
                        print(f"  [{idx}/{len(subset)}] ✗ {job['title'][:24]} 未取到有效正文（{len(text)} 字）")

                    if idx < len(subset):
                        time.sleep(random.uniform(min_delay, max_delay))
                        if idx % batch_size == 0:
                            p = random.uniform(pause_lo, pause_hi)
                            print(f"  [pause] 已抓 {idx} 条，长停顿 {p:.0f}s 降低风控压力…")
                            time.sleep(p)
        except Exception as e:
            print(f"[warn] {site} 会话异常：{e}")
    print(f"\n完成：新增 JD {done} 条，未取到 {miss} 条")


def cmd_match(args) -> None:
    ensure_dirs()
    cfg = load_config()
    profile = resumemod.load_profile()
    jobs = db.load_jobs()
    if not jobs:
        print("库里没有岗位，先跑 collect 或 demo")
        return
    kept, dropped, no_jd, out_city = [], 0, 0, 0
    for job in jobs:
        if matchmod.excluded_by_title(job["title"], cfg):
            dropped += 1
            continue
        # JD 门禁：没抓到 JD 正文的岗位暂不参与匹配（也就不会进报告/Excel/看板）
        if not jdmod.is_jd_ready(job, cfg):
            no_jd += 1
            continue
        # 城市范围：不在求职范围且非远程的岗位直接跳过
        if matchmod.excluded_by_city(job, cfg):
            out_city += 1
            continue
        jd_text = job["jd"]
        job["_jd_skills"] = jdmod.jd_skills(jd_text)
        r = matchmod.score_job(job, profile, cfg)
        db.save_score(job["job_id"], r["total"], r["subs"], r["matched"],
                      r["missing"], r["advice"], r["pitch"], r["flags"])
        kept.append(r["total"])
    print(f"打分完成：{len(kept)} 条（按岗位名过滤 {dropped} 条，无 JD 跳过 {no_jd} 条，"
          f"城市范围外跳过 {out_city} 条）")
    if kept:
        import statistics

        print(f"  分数 中位 {statistics.median(kept):.0f}｜最高 {max(kept):.0f}"
              f"｜≥70 分 {sum(1 for t in kept if t >= 70)} 条")


def cmd_report(args) -> None:
    ensure_dirs()
    cfg = load_config()
    profile = resumemod.load_profile()
    all_scored = db.load_scored()
    scored = [j for j in all_scored if jdmod.is_jd_ready(j, cfg)]
    skipped_no_jd = len(all_scored) - len(scored)
    if not scored:
        print("没有可出报告的打分结果：只有抓到 JD 正文的岗位才进 Excel。"
              + (f"（已排除 {skipped_no_jd} 条无 JD）" if skipped_no_jd else "")
              + "\n先跑 python run.py enrich 补抓 JD，再跑 match")
        return
    min_score = args.min_score if args.min_score is not None else 0
    scored = [j for j in scored if j["total"] >= min_score]
    if not args.include_demo:
        scored = [j for j in scored if not j["is_demo"]]
    market = reportmod.market_analysis(scored, profile)
    text = reportmod.render_markdown(scored, profile, cfg, market, top=args.top)
    md = reportmod.write_report(text)
    xlsx = reportmod.write_excel(scored, market, cfg=cfg)
    print(f"报告已生成：\n  {md}\n  {xlsx}")
    print(f"共 {len(scored)} 条有 JD 的岗位，≥80 分 {sum(1 for j in scored if j['total'] >= 80)} 条"
          + (f"（已排除 {skipped_no_jd} 条无 JD，未计入 Excel）" if skipped_no_jd else ""))


def cmd_analyze(args) -> None:
    ensure_dirs()
    from rich.console import Console
    from rich.table import Table

    cfg = load_config()
    profile = resumemod.load_profile()
    # 市场画像只统计有 JD 正文的岗位（与 Excel 口径一致）
    jobs = [j for j in db.load_jobs() if jdmod.is_jd_ready(j, cfg)]
    if not jobs:
        print("库里没有抓到 JD 正文的岗位，先跑 collect + enrich")
        return
    for j in jobs:
        j["_jd_skills"] = jdmod.jd_skills(j["jd"])
    market = reportmod.market_analysis(jobs, profile)
    console = Console()
    console.print(f"[bold]{market['total']}[/bold] 条岗位 · "
                  f"你的技能覆盖 {len(market['have_skills'])} 项 · "
                  f"缺口 {len(market['gap_skills'])} 项")

    t = Table(title="市场高频技能 vs 你的简历", show_lines=False)
    t.add_column("技能"); t.add_column("岗位提及"); t.add_column("状态"); t.add_column("类别")
    have = {s for s, _ in market["have_skills"]}
    merged = market["have_skills"][:10] + market["gap_skills"][:10]
    for s, n in merged:
        t.add_row(s, str(n), "[green]已具备[/green]" if s in have else "[red]缺口[/red]",
                  matchmod.sk.skill_cat(s))
    console.print(t)

    if market["salary_by_city"]:
        t2 = Table(title="薪资分布（月薪中位，K）")
        for col in ("城市", "样本", "最低", "中位", "最高"):
            t2.add_column(col)
        for c, st in market["salary_by_city"].items():
            t2.add_row(c, str(st["n"]), str(st["min"]), str(st["median"]), str(st["max"]))
        console.print(t2)
    print("完整分析见 report 生成的 Excel「技能画像 / 薪资分布」页")


def cmd_verify(args) -> None:
    """手动过验证/登录：打开可见浏览器，处理完自动关闭连接。"""
    cfg = load_config()
    from .browser import Session
    from .collectors import boss, liepin

    sites = ["boss", "liepin"] if args.site == "all" else [args.site]
    for site in sites:
        mod = boss if site == "boss" else liepin
        url = (f"https://www.zhipin.com/web/geek/job?city={cfg['search']['city_code_boss']}"
               if site == "boss" else
               liepin.search_url("系统集成", cfg["search"]["city_code_liepin"], 0))
        with Session(cfg, site) as session:
            session.goto(url)
            print(f"\n[{site}] 已打开 {url}")
            session.pass_challenge(timeout=int(cfg["collector"].get("captcha_timeout", 180)))
            try:
                mod.ensure_login(session, cfg)
                print(f"[ok] {site} 状态正常")
            except Exception as e:
                print(f"[warn] {site}: {e}")
    print("\n处理完成。若刚过验证，30 分钟内不要再跑大批量抓取。")


def cmd_open(args) -> None:
    """把登录页开在真实浏览器里，登录动作全部交给你自己操作。"""
    cfg = load_config()
    from .browser import Session, site_profile
    from .collectors import liepin

    targets = [("boss", "https://www.zhipin.com/web/user/?ka=header-login")]
    if args.site in ("all", "liepin"):
        targets.append(("liepin", liepin.LOGIN_MARK))
    if args.site != "all":
        targets = [t for t in targets if t[0] == args.site]

    for name, url in targets:
        port, pdir = site_profile(cfg, name)
        with Session(cfg, name) as session:
            session.goto(url)
            session.bring_to_front()
            print(f"[{name}] 已打开 {url}（profile={pdir.name} 端口={port}）")
        note = ("请在窗口里扫码登录 BOSS" if name == "boss"
                else "猎聘不要求登录（登录态反而更易被检测），这里只是给你自己看页面用")
        print(f"    → {note}")

    print("\n登录完跑 `python run.py check` 看状态，或直接告诉我继续。")


def cmd_check(args) -> None:
    """只读检查登录态：不跳转你正在扫码的页面。"""
    cfg = load_config()
    import time as _t

    from .browser import Session, is_challenge
    from .collectors import boss, liepin

    def ev(page, js, default=False):
        try:
            return page.evaluate(js)
        except Exception:
            return default

    wait = int(getattr(args, "wait", 0) or 0)
    want = ["boss", "liepin"] if args.site == "all" else [args.site]

    for site in want:
        with Session(cfg, site) as session:
            host = "zhipin" if site == "boss" else "liepin"
            page = None
            for p in session.page.context.pages:
                if host in (p.url or ""):
                    page = p
                    break
            if page is None:
                page = session.page.context.new_page()
                page.goto("https://www.zhipin.com/" if site == "boss" else liepin.LOGIN_MARK,
                          wait_until="domcontentloaded", timeout=45000)

            if wait:
                print(f"[{site}] 等待登录中（最多 {wait} 秒）…")
                t0 = _t.time()
                while _t.time() - t0 < wait:
                    ok = bool(ev(page, boss.COOKIE_JS if site == "boss" else liepin.LOGIN_JS))
                    print(f"  [{int(_t.time() - t0):>3}s] {site}={'✓' if ok else '✗'}")
                    if ok:
                        break
                    _t.sleep(8)

            if site == "boss":
                cookie = bool(ev(page, boss.COOKIE_JS))
                ok = False
                if cookie:
                    try:
                        data = page.evaluate(
                            """async (url) => {
                                const r = await fetch(url, {credentials: 'include',
                                  headers: {'accept': 'application/json, text/plain, */*',
                                            'x-requested-with': 'XMLHttpRequest'}});
                                return await r.json();
                            }""",
                            f"{boss.LIST_API}?scene=1&query=%E7%B3%BB%E7%BB%9F%E9%9B%86%E6%88%90"
                            f"&city={cfg['search']['city_code_boss']}&page=1&pageSize=5",
                        )
                        ok = data.get("code") == 0 and bool(
                            (data.get("zpData") or {}).get("jobList"))
                        print(f"BOSS 搜索接口：code={data.get('code')}"
                              f"{'（正常）' if ok else '（' + str(data.get('message')) + '）'}")
                    except Exception as e:
                        print(f"BOSS 接口检查失败：{e}")
                print(f"BOSS   ：{'已登录 ✓' if ok else ('有 cookie 但接口未通过 ✗' if cookie else '未登录 ✗')}")
            else:
                logged = bool(ev(page, liepin.LOGIN_JS))
                n = ev(page, "() => document.querySelectorAll('.job-card, [class*=\"jobCardPcContainer\"]').length", 0)
                print(f"猎聘   ：登录={'是（建议退出，走未登录 profile）' if logged else '否（预期）'}"
                      f"，当前页卡片 {n} 条")

            if is_challenge(page):
                print(f"⚠️ {page.url[:50]} 停在安全验证页/被检测，请在窗口里处理")


def cmd_serve(args) -> None:
    """起本地台账服务：网页勾选直接写 Excel。"""
    from .server import serve

    serve(port=args.port, open_browser=not args.no_open)


def cmd_ledger(args) -> None:
    """看台账现状（不启动服务）。"""
    from .ledger import load_ledger

    led = load_ledger()
    s = led.summary()
    print(f"台账文件：{led.path}")
    print(f"  {'已存在' if led.exists else '还没生成（第一次在网页上勾选时自动创建）'}")
    print(f"  状态：{s['counts']}")
    print(f"  投递反馈：{ {k: v for k, v in s['feedback'].items() if v} or '空'}")
    if led.exists:
        print("  想改就直接用 Excel 打开这个文件，改完刷新网页即可。")


def cmd_status(args) -> None:
    cfg = load_config()
    st = db.stats()
    print(f"岗位总数 {st['total']}（演示 {st['demo']}）｜已打分 {st['scored']}")
    print(f"数据源分布：{st['by_source'] or '空'}")
    print(f"今日各站页数：boss={db.pages_collected_today('boss')} "
          f"liepin={db.pages_collected_today('liepin')} "
          f"(上限 {cfg['collector']['daily_page_limit']})")
    edl = int((cfg["collector"].get("enrich") or {}).get("daily_limit", 100))
    print(f"今日补抓 JD：boss={db.details_fetched_today('boss')} "
          f"liepin={db.details_fetched_today('liepin')} (每站上限 {edl})")
    plan = citymod.city_plan(cfg)
    budgets = citymod.tier_budgets(cfg)
    tiers = sorted({c["tier"] for c in plan})
    print("城市优先级：" + " → ".join(
        f"T{t}({budgets.get(t, 0)}页/天) " + "/".join(c["name"] for c in plan if c["tier"] == t)
        for t in tiers))
    cd = {s: db.cooldown_remaining(s) for s in ("boss", "liepin")}
    if any(cd.values()):
        print(f"冷却中：{ {k: f'{v}分钟' for k, v in cd.items() if v} }")
    m = resumemod.RESUME_JSON
    print(f"简历解析：{'已解析 ' + str(m) if m.exists() else '未解析'}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python run.py", description="求职匹配工作台")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="初始化目录和数据库").set_defaults(func=cmd_init)
    sub.add_parser("demo", help="写入演示岗位，验证全流程").set_defaults(func=cmd_demo)

    r = sub.add_parser("resume", help="解析简历")
    r.add_argument("--file", help="简历路径（默认取 data/resume 下最新的）")
    r.set_defaults(func=cmd_resume)

    l = sub.add_parser("login", help="打开浏览器登录 BOSS / 猎聘")
    l.add_argument("--site", default="all", choices=["boss", "liepin", "all"])
    l.set_defaults(func=cmd_login)

    v = sub.add_parser("verify", help="手动过安全验证 / 登录（弹真实窗口）")
    v.add_argument("--site", default="all", choices=["boss", "liepin", "all"])
    v.set_defaults(func=cmd_verify)

    op = sub.add_parser("open", help="打开两个站的登录页（你自己扫码）")
    op.add_argument("--site", default="all", choices=["boss", "liepin", "all"])
    op.set_defaults(func=cmd_open)

    ck = sub.add_parser("check", help="检查两个站的登录状态")
    ck.add_argument("--wait", type=int, default=0, help="等待登录的秒数（扫码后自动检测）")
    ck.set_defaults(func=cmd_check)

    pr = sub.add_parser("probe", help="诊断站点结构（改版排查用）")
    pr.add_argument("--site", default="all", choices=["boss", "liepin", "all"])
    pr.add_argument("--headless", action="store_true", help="用无头模式跑，不弹窗口")
    pr.set_defaults(func=cmd_probe)

    c = sub.add_parser("collect", help="抓岗位列表（不带参数=按城市优先级预算轮转；带参数=显式模式）")
    c.add_argument("--site", default="all", choices=["boss", "liepin", "all"])
    c.add_argument("--keyword", nargs="*", help="覆盖配置里的关键词")
    c.add_argument("--city", nargs="*", help="只抓指定城市（name，可多个；显式模式）")
    c.add_argument("--pages", type=int, help="每个关键词每个城市抓几页（显式模式）")
    c.add_argument("--dry-run", action="store_true", help="只打印今日采集计划，不启动浏览器")
    c.add_argument("--headless", action="store_true", help="无头模式（调试用，正式抓取不建议）")
    c.set_defaults(func=cmd_collect)

    e = sub.add_parser("enrich", help="补抓 JD 正文（≥门槛才入库；带控频/冷却）")
    e.add_argument("--max", type=int, default=0, help="最多补抓多少条（0=不限，受每日限额约束）")
    e.add_argument("--site", default="all", choices=["boss", "liepin", "all"])
    e.set_defaults(func=cmd_enrich)

    m = sub.add_parser("match", help="简历 × 岗位打分")
    m.set_defaults(func=cmd_match)

    rp = sub.add_parser("report", help="输出 Markdown + Excel 报告")
    rp.add_argument("--top", type=int, default=15)
    rp.add_argument("--min-score", type=float, default=None)
    rp.add_argument("--include-demo", action="store_true", help="把演示岗位也纳入报告")
    rp.set_defaults(func=cmd_report)

    sub.add_parser("analyze", help="市场画像（技能/薪资）").set_defaults(func=cmd_analyze)
    sub.add_parser("status", help="查看当前状态").set_defaults(func=cmd_status)

    sv = sub.add_parser("serve", help="启动看板服务（网页勾选直接写 Excel 台账）")
    sv.add_argument("--port", type=int, default=8765)
    sv.add_argument("--no-open", action="store_true", help="只起服务，不自动开浏览器")
    sv.set_defaults(func=cmd_serve)

    sub.add_parser("ledger", help="查看 Excel 台账现状").set_defaults(func=cmd_ledger)
    return p


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ensure_dirs()
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except KeyboardInterrupt:
        print("\n已中断")
    except FileNotFoundError as e:
        print(f"[!] {e}")
        sys.exit(1)
    except RuntimeError as e:
        print(f"[!] {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
