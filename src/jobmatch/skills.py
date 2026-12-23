"""技能词典：用于简历与 JD 的技能抽取、覆盖率加权。

结构：name 为规范名，aliases 为站内/简历里可能出现的写法，
w 为技能权重（核心技能 1.0 / 相关技能 0.7 / 软技能 0.5），cat 为分组。
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Skill:
    name: str
    cat: str
    w: float
    aliases: tuple[str, ...] = ()


_RAW = [
    # ---------- 操作系统 / 基础 ----------
    ("Linux", "OS", 1.0, ["linux", "GNU/Linux", "CentOS", "RedHat", "RHEL"]),
    ("Ubuntu", "OS", 0.5, ["ubuntu", "Debian", "debian"]),
    ("麒麟/统信", "OS", 0.7, ["麒麟", "银河麒麟", "Kylin", "统信", "UOS", "信创"]),
    ("Windows Server", "OS", 0.6, ["windows server", "AD域", "活动目录", "域控"]),
    ("Shell", "OS", 0.9, ["shell", "bash", "Shell脚本", "shell脚本"]),
    ("TCP/IP", "网络", 0.8, ["tcp/ip", "tcp ip", "网络协议", "三层交换", "路由"]),
    ("网络设备", "网络", 0.7, ["交换机", "防火墙", "VLAN", "vlan", "负载均衡"]),
    ("IB/RDMA", "网络", 0.9, ["infiniband", "IB网络", "rdma", "roce", "无损网络"]),
    # ---------- 编程 ----------
    ("Python", "编程", 0.9, ["python"]),
    ("C/C++", "编程", 0.7, ["c++", "c语言", "cpp"]),
    ("Go", "编程", 0.6, ["golang", "go语言"]),
    ("Java", "编程", 0.5, ["java", "springboot", "spring boot"]),
    ("JavaScript", "编程", 0.4, ["javascript", "js", "前端"]),
    ("SQL", "编程", 0.6, ["sql", "存储过程"]),
    ("Git", "工具", 0.6, ["git", "gitlab", "github"]),
    ("Ansible", "工具", 0.7, ["ansible", "saltstack", "puppet"]),
    ("Terraform", "工具", 0.5, ["terraform", "iac"]),
    # ---------- 虚拟化 / 云原生 ----------
    ("Docker", "云原生", 1.0, ["docker", "容器"]),
    ("Kubernetes", "云原生", 1.2, ["kubernetes", "k8s", "k8S", "容器编排"]),
    ("Helm", "云原生", 0.6, ["helm"]),
    ("Rancher", "云原生", 0.5, ["rancher"]),
    ("KVM/QEMU", "虚拟化", 1.0, ["kvm", "qemu", "libvirt", "virsh"]),
    ("VMware", "虚拟化", 0.8, ["vmware", "vsphere", "esxi", "vsan"]),
    ("OpenStack", "虚拟化", 0.7, ["openstack", "nova", "cinder", "neutron"]),
    ("Proxmox", "虚拟化", 0.4, ["proxmox", "pve"]),
    ("超融合", "虚拟化", 0.6, ["超融合", "hci"]),
    # ---------- 存储 ----------
    ("Ceph", "存储", 1.0, ["ceph", "rbd", "radosgw"]),
    ("分布式存储", "存储", 0.9, ["分布式存储", "对象存储", "块存储", "文件存储", "lustre", "gpfs", "minio"]),
    ("NFS/iSCSI", "存储", 0.7, ["nfs", "iscsi", "smb", "cifs"]),
    ("RAID/磁盘", "存储", 0.6, ["raid", "lvm", "mdadm", "硬盘", "nvme", "ssd"]),
    ("备份容灾", "存储", 0.6, ["备份", "容灾", "双活", "灾备"]),
    # ---------- 中间件 / 数据库 ----------
    ("MySQL", "数据库", 0.6, ["mysql"]),
    ("PostgreSQL", "数据库", 0.5, ["postgresql", "postgres", "pg"]),
    ("Redis", "数据库", 0.5, ["redis"]),
    ("MongoDB", "数据库", 0.4, ["mongodb"]),
    ("Kafka", "中间件", 0.5, ["kafka"]),
    ("RabbitMQ", "中间件", 0.4, ["rabbitmq", "消息队列"]),
    ("Nginx", "中间件", 0.7, ["nginx", "tomcat", "apache"]),
    ("HAProxy/Keepalived", "中间件", 0.8, ["haproxy", "keepalived", "高可用", "主备"]),
    # ---------- 监控 / 运维 ----------
    ("Prometheus", "监控", 0.8, ["prometheus", "promql"]),
    ("Grafana", "监控", 0.6, ["grafana"]),
    ("Zabbix", "监控", 0.6, ["zabbix", "nagios"]),
    ("ELK", "监控", 0.5, ["elk", "elasticsearch", "logstash", "kibana"]),
    ("自动化运维", "运维", 0.9, ["自动化运维", "运维自动化", "devops", "cicd", "ci/cd", "持续集成"]),
    ("故障排查", "运维", 1.0, ["故障排查", "故障处理", "排障", "troubleshooting", "问题定位"]),
    ("性能调优", "运维", 0.9, ["性能调优", "性能优化", "调优", "压测", "benchmark"]),
    # ---------- 硬件 / 智算 ----------
    ("GPU", "硬件", 1.0, ["gpu", "显卡", "算力卡", "加速卡", "rtx4090", "a100", "h100", "昇腾", "npu"]),
    ("CUDA", "硬件", 0.9, ["cuda", "cudnn", "cuda toolkit"]),
    ("NVIDIA驱动", "硬件", 0.8, ["nvidia", "显卡驱动", "driver", "nvidia-smi"]),
    ("NCCL/MPI", "智算", 1.0, ["nccl", "mpi", "openmpi", "多机多卡", "集合通信", "allreduce"]),
    ("PCIe", "硬件", 0.7, ["pcie", "pci-e", "bdf", "lspci"]),
    ("服务器硬件", "硬件", 0.8, ["服务器硬件", "整机", "上架", "装机", "bios", "bmc", "ipmi", "idrac"]),
    ("HPC", "智算", 1.2, ["hpc", "高性能计算", "超算", "集群", "并行计算"]),
    ("Slurm/LSF", "智算", 0.8, ["slurm", "lsf", "pbs", "作业调度"]),
    ("智算平台", "智算", 1.2, ["智算", "算力平台", "算力网络", "ai平台", "训练平台", "推理平台"]),
    ("大模型部署", "智算", 1.0, ["大模型", "llm", "vllm", "推理部署", "微调", "deepseek", "qwen", "模型服务"]),
    ("RISC-V", "智算", 0.7, ["risc-v", "riscv", "openharmony", "欧拉", "openEuler"]),
    # ---------- 测试 / 工具链 ----------
    ("自动化测试", "测试", 0.8, ["自动化测试", "pytest", "unittest", "selenium", "playwright", "robot framework"]),
    ("LAVA/CI测试", "测试", 0.6, ["lava", "jenkins", "gitlab ci", "流水线", "ci测试"]),
    ("测试用例设计", "测试", 0.7, ["测试用例", "测试方案", "缺陷管理", "bug跟踪", "jira", "禅道"]),
    ("接口测试", "测试", 0.5, ["接口测试", "postman", "jmeter", "抓包"]),
    # ---------- 交付 / 软技能 ----------
    ("项目实施", "交付", 1.0, ["项目实施", "项目交付", "交付", "实施交付", "现场实施", "上线部署"]),
    ("方案编写", "交付", 0.9, ["方案编写", "技术方案", "解决方案", "标书", "招投标", "投标", "售前"]),
    ("客户沟通", "交付", 0.7, ["客户沟通", "需求沟通", "客户培训", "汇报", "对接客户"]),
    ("项目管理", "交付", 0.7, ["项目管理", "进度管理", "风险管控", "pmp", "项目经理"]),
    ("文档编写", "交付", 0.6, ["文档编写", "技术文档", "操作手册", "sop", "验收文档", "交付文档"]),
    ("运维值守", "交付", 0.5, ["7*24", "7x24", "值班", "驻场运维", "巡检"]),
]

SKILLS: list[Skill] = [Skill(n, c, w, tuple(a)) for n, c, w, a in _RAW]

_BY_FIRST_CHAR: dict[str, list[Skill]] = {}
for _s in SKILLS:
    _alias_set = {_s.name.lower(), *(a.lower() for a in _s.aliases)}
    for _a in _alias_set:
        _BY_FIRST_CHAR.setdefault(_a[0], []).append(_s)

_ASCII = re.compile(r"^[a-z0-9\.\+\#\-\s/]+$")


def _hit(alias: str, text: str) -> bool:
    if _ASCII.match(alias):
        # 英文/缩写按边界匹配，避免 "go" 命中 "google"
        pat = r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"
        return re.search(pat, text) is not None
    return alias in text


def norm_text(text: str) -> str:
    if not text:
        return ""
    t = text.lower()
    t = t.replace("，", ",").replace("：", ":").replace("　", " ")
    return t


def extract_skills(text: str) -> dict[str, float]:
    """返回 {技能名: 出现次数}。同一技能多个别名只计一次/按别名数累加。"""
    t = norm_text(text)
    if not t:
        return {}
    found: dict[str, float] = {}
    seen: set[str] = set()
    for ch in set(t):
        for sk in _BY_FIRST_CHAR.get(ch, []):
            if sk.name in seen:
                continue
            aliases = {sk.name.lower(), *(a.lower() for a in sk.aliases)}
            for a in aliases:
                if _hit(a, t):
                    seen.add(sk.name)
                    found[sk.name] = t.count(a) if len(a) > 2 else 1
                    break
    return found


def skill_weight(name: str) -> float:
    for s in SKILLS:
        if s.name == name:
            return s.w
    return 0.5


def skill_cat(name: str) -> str:
    for s in SKILLS:
        if s.name == name:
            return s.cat
    return "其他"
