# Backfilling Short GPU Jobs When Wide Jobs Need a Reservation

**梁家聪（Jiacong Liang） · 研究报告与软件复现包 v1.0.0 · 2026-12-03**

Guard completed 7,460 of 8,057 jobs by the 24-hour cutoff on 28 held-out trace days. EASY completed 7,499. The tenant fairness criterion passed. The wide-job wait and meaningful throughput criteria did not. The English and Chinese manuscripts accompany the same software release. [Final research audit](AUDIT.md) · [Citation](CITATION.cff) · [Licenses](LICENSES.md)

短作业借用宽作业的预留卡时，调度器同时记住**哪几张卡**和**最迟何时归还**。能在预留组以外放下的作业直接启动。必须借用组内卡时，候选域上的剩余时长上估计、恢复读取及检查点写入须能放进窗口。宽作业久候后，准入预算再收紧。若借用者超时则到期保存、让位。原先占卡的作业若也超时，宽作业仍可能推迟。

在 Alibaba PAI v2020 的 28 个留出日，模拟 32 卡的结果是一个负结果。8,057 个作业中有 353 个需至少四张卡。开发集预先选出的可比对手是 EASY。每种策略都获得 21,504 个模拟卡时。

| 主终点或护栏 | EASY | Guard | 配对差及 95% 区间 |
|---|---:|---:|---:|
| 日末完成作业/配置 GPU 小时 | 0.3487 | 0.3469 | −0.0018 [−0.0081, +0.0029] |
| 宽作业每日首次等待 p95 的均值，小时 | 8.95 | 8.48 | −0.47 [−2.21, +1.12] |
| 租户完成比例的 Jain 指数 | 0.9327 | 0.9280 | −0.0046 [−0.0143, +0.0017] |

Guard 日末共完成 7,460 个，EASY 完成 7,499 个。公平非劣通过。允许的等待上限为 EASY 的 1.10 倍加 60 秒，实际“超出上限”的区间上端为 +0.28 小时，等待非劣未通过。吞吐增益区间的上端也达不到最低有意义差值 +0.005 个作业/卡时。对手选择、判断规则和原始输入哈希见 [冻结记录](config/freeze.json) 与 [实验设计](config/design.json)。

## 论文与结果

| 交付物 | 文件 |
|---|---|
| 中文 IEEE 会议论文 | [PDF](paper/gang-backfill-zh.pdf) · [LaTeX](paper/gang-backfill-zh.tex) |
| English IEEE conference manuscript | [PDF](paper/gang-backfill-en.pdf) · [LaTeX](paper/gang-backfill-en.tex) |
| 引用、公式、图表与数值 | [共享 BibTeX](paper/references.bib) · [共享排版](paper/shared.tex) · [数值与图表生成](scripts/analyze.py) |
| 调度与实验 | [在线准入、分配与基线](scripts/scheduler.py) · [隐藏时长的回放环境](scripts/replay.py) · [冻结与评测入口](scripts/experiment.py) |
| 完整结果 | [逐策略汇总](results/policy-summary.csv) · [按日配对区间](results/paired-intervals.csv) · [敏感性](results/sensitivity.csv) · [测试日原始指标](results/test-main-days.csv) |
| 可追溯验证 | [输入与许可](DATA.md) · [相关工作及可证伪判据](RELATED_WORK.md) · [Lean 对应关系](formal/README.md) · [逐段审计](results/audit.json) · [双语 PDF 核对](results/paper-check.json) |

两版均使用 IEEEtran 会议双栏。三条公式、两张表、一幅图及十二条参考文献的编号一致，共享数值表和实验结论。两版均已渲染并逐页检查，中文字体、表格边界、图中区间及参考文献均可读。

## 一条命令复现

已安装锁定依赖、Lean、OpenCL 和排版工具后，在项目根目录运行全部验证。

```powershell
python reproduce.py --all
```

程序在 `tmp/verify-*` 建立独立目录，从数据校验、九项正确性测试、开发小试和冻结开始，再运行全部测试策略、数据审计、逐卡重建、Lean、单卡校准、原论文复现和两版 PDF 编译与渲染。结束时校验全部 1,848 行策略日结果、统计表及 15 个压缩的原始回放日志。机器耗时、物理 GPU 性能和 PDF 文件哈希随设备或字体而变。完整复现已独立运行。[复现摘要](results/reproduction.json) · [终审记录](AUDIT.md)

只复现 CPU 轨迹结果可执行 `python reproduce.py`。主回放、区间与审计仅用 Python 标准库。本次干净环境为 Windows x64、CPython 3.13.13、zlib 1.3.1。建议在新建 venv 内用 `python -m pip install --require-hashes -r requirements-audit.lock` 安装锁定依赖，另需 OpenCL GPU 与驱动、Lean 4.19.0、Tectonic（本次 0.15.0）或 XeLaTeX/BibTeX/latexmk，以及 Poppler 的 pdftoppm。Tectonic 首次构建需取得相应 TeX 资源。中文默认使用宋体，其他平台可使用 Fandol。字体由系统或 TeX 发行版提供。

## 读取实验记录

- [数据与字段](DATA.md) 说明真实时间戳、声明宽度假设、历史成功条件、设备型号及检查点假设。复现时会取得并核验发布方原始输入。所有日志以 `s` 表示秒，`gpu_s` 表示卡秒。
- `results/jobs/*-jobs.csv.gz` 包含各配置的每个作业、预测、真实参考时长、首次获卡、最终完成、总排队、回收与开销。`*-segments.csv.gz` 为主容量开发和测试的逐卡分配，记录整组卡号、开始、恢复完成、结束、运行速度与归还原因。[审计代码](scripts/audit.py)
- [主设置日表](results/test-main-days.csv) 中 `done` 和 `unfinished` 在第 24 小时截数，`wide_p95_s` 对所有宽作业首次等待取最近秩分位数，`queue_s` 含被回收后的再次等待，`jct_s` 测至排空。占用率含读写成本。碎片只累计全局空卡足够但任一域凑不齐最早等待宽作业时的空闲卡秒。各日等权。
- 预注册比较是 Guard 与 EASY。事后按两项点估计护栏筛出的最高吞吐为 PredSJF 的 0.3523，Guard 相对它的差为 −0.0053 [−0.0125, −0.0003]。16 卡时吞吐下降且公平越过点估计容限，64 卡时两者相同。逐日时序依赖另用三日循环块检查。[完整区间](results/paired-intervals.csv)
- [单卡测量](results/gpu-profile.csv) 包含两种 FP32 SGD 尺度，每种三个输入种子。单卡每秒千样本的中位数分别为 930.5、525.3，与 PAI 型号之间没有换算关系。首步与 CPU 参考一致，后续损失下降。[设备与驱动](logs/gpu-environment.json)
- [独立上游复现](results/prior-reproduction.json) 对账作者的 656 个灵骏作业、19 档容量及六种策略。原作者 114 格平均 JCT 的最大复现偏差为零分钟。[逐格结果](results/prior-sweep.csv)
- [Lean 源文件](formal/Gang.lean)、[公理报告](logs/lean-axioms.log) 和 [差分检查](results/formal.json) 分别支持账本物理配额、成组授权、已占槽位不被覆盖、条件交接和已知时长的放宽上界。原有作业超时导致预约滑移、请求宽度不可行等反例均有 [可执行测试](tests/test_replay.py)。

## 成本与尚待验证的事项

本机为 AZW SER8、Ryzen 7 8845HS（8 核 16 线程）和 Radeon 780M，Windows 11 内核 10.0.26200。首次固定输入准备耗时 6.76 秒。点估计拟合和余量校准实测约 0.034 秒。七日开发小试的 32/16/64 卡三档分别约 1.46/3.26/1.17 秒，336 个主测试策略日约 4.65 秒（含日志）。独立 OpenCL 小试的初次编译约 0.289 秒，正式计时运行中程序构建约 0.016 秒。总检查点读写开销按截止点计，Guard 为 1.08 个模拟卡时，LeaseEASY 为 2.38 个。[环境与拟合成本](logs/environment.json) [开发日志](logs/dev.log) [测试日志](logs/test-replay.log)

轨迹缺少训练步数、词元和质量目标，主终点仅支持完成作业数与等待。固定速比、跨域放置、成功保存及固定读写成本属于模型假设。现场部署还需测量原有作业的释放误差、存储争用、保存失败与回滚、跨卡通信及同质量训练进展。一个实机预算是 32 张卡 × 两个策略 × 三组配对运行 × 每组两小时，共 384 卡时，另计两个模型尺度的进展、读写与失败恢复校准。该实验尚未执行。回放没有永久丢单，所有截止点未完成项均继续排空并计入延迟。未作无饥饿保证。

软件和证明采用 MIT，论文和自制图表采用 CC BY 4.0。学术引用使用本软件复现包的版本 DOI。作者提出问题、验证要求并授权发布，OpenAI Codex 辅助实现、形式化、实验、分析和双语稿件。原始 PAI 数据、逐作业记录和带租户标识的统计量由获取脚本在本地生成。[许可范围](LICENSES.md) · [数据说明](DATA.md)

核验刚解压的发行包可运行 `python scripts/verify_manifest.py . --strict`，直接核验 Zenodo ZIP 可运行 `python scripts/verify_manifest.py ARCHIVE.zip`。SHA-256 清单覆盖除清单本身外的全部标签文件。可选 `--input-cache PATH` 只复用原始下载和 IEEE 模板，格式与本项目的 `data/raw`、`tmp/prior.zip`、`tmp/tex` 对应，重演会重新生成拟合、回放、统计和图表。
