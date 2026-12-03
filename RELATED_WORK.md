# 直接对照、增量与可证伪结果

核对日期为 2026-12-02。与本题最接近的公开 GPU 研究已比较短作业回填和时长预测。这里检验的增量是同域卡号、上分位时长、到期回收和等待老化共同作用时的受约束完成吞吐。三种消融和同样能回收的 EASY 单独拆分这些因素。

| 已有工作做了什么 | 本题改变的变量 | 何种结果会推翻附加收益 |
|---|---|---|
| Mu’alem 与 Feitelson 的 EASY 在预测释放时间保护队首。Tsafrir 等使用历史估计并修正运行中被低估的时长。 | 保持公共点预测器，加入时长余量和可强制执行的设备归还期限，另保留 LeaseEASY。 | 完成率达不到实际意义阈值，或尾部与公平中任一项越界。 |
| Malabanan 在灵骏及 Helios 上比较严格 FIFO、first-runnable、预测顺序与放置。 | 先复现作者的灵骏 19 容量点，再在 PAI 检验固定域的借用与可回收窗口，测试终点改为两项护栏下的完成数。 | 仅相对严格 FIFO 有提升，共享预测器的 EASY 或预测短作业基线已达到相同或更高的效率。 |
| Gavel 在设备类型之间按有效吞吐分配，Sia 优化弹性训练配置与归一化 goodput。 | 给定固定宽度，按租户有效服务、每域背包求解两个标明范围的适配。同时比较原始简单队列。 | 固定宽度的异构对手在公平、等待允许的范围内完成更多作业。 |
| ATLAS 以提交时可见的特征预测 PAI 时长。Kumar 在 HPC 轨迹上测试预测区间和公平。 | 保持预测器不变，比较真实投影到同域卡的预约、借用成本和宽作业日 p95。 | 区间校准失配，或更少回收不能换来满足联合门槛的收益。 |
| 阿里 SpotGPU 实测回收闲置容量及代价，OpenAI 报道大规模 Kubernetes 的成组与配额管理。 | 在两类合成设备、两档域形状、三档容量及多种回收成本下做配对回放。 | 更换速比或成本即翻转结论，或真实集群无法满足固定的写入时界。 |

## 版本和执行范围

- EASY 和预测修正取自 TPDS 2001、2007 的正式版本。两者在本项目中由同一事件回放器实现。[EASY](https://doi.org/10.1109/71.932708) [预测修正](https://doi.org/10.1109/TPDS.2007.70606)
- Gavel 对应 OSDI 2020，作者仓库提交 `c4fa40097339e9608ab71fd64c8bdea96a5e4a4c`。Gavel-R 以租户累计有效服务近似公平轮转，省略原优化器与分时执行。[论文](https://www.usenix.org/conference/osdi20/presentation/narayanan-deepak) [作者仓库](https://github.com/stanford-futuredata/gavel/tree/c4fa40097339e9608ab71fd64c8bdea96a5e4a4c)
- Sia 对应 SOSP 2023，作者工件提交 `aaf7a0de7b6cb5eab06ea020467ede5d2fd18e70`。Sia-R 使用固定宽度、域内效用背包，省略全局 MIP、弹性和学习效率估计。两种适配均在本机实际运行。[论文](https://doi.org/10.1145/3600006.3613175) [作者仓库](https://github.com/siasosp23/artifacts/tree/aaf7a0de7b6cb5eab06ea020467ede5d2fd18e70)
- Malabanan 对应 Array 2026 正式文章 101374。作者仓库提交 `70b28a5dde7c136599d00b1565e5bde72bf5a878`，灵骏数据提交 `2ad3fd1e2fd16222cc018827fb84f3a3ff220bb9`。从原始三表运行作者预处理，再执行其原版六策略和全部 19 个容量点。每格 656 个作业全部完成，平均 JCT 对发布表的最大绝对偏差为 0.0 分钟。此项复现使用已发布预测，未重新训练原论文的 GBM 或执行 Helios 自助法。[论文](https://doi.org/10.1016/j.array.2026.101374) [逐项对账](results/prior-sweep.csv)
- ATLAS 对应 ICLR 2026 正式论文。会方页面列出的作者仓库在本次 `git ls-remote` 返回 repository not found，未取得可核对的提交号。采用的是论文的因果字段区分，主数据直接来自发布方。[论文及作者所列工件](https://proceedings.iclr.cc/paper_files/paper/2026/hash/de15d58b049530fe7df634f71e47164b-Abstract-Conference.html)
- SpotGPU 对应 OSDI 2026 正式系统论文。数据发布与生产调度器实现是不同工件，本文没有运行其生产实现。Kumar 对应 2026-04-14 的 Research Square v1，正文未提供可锁定的代码地址。两者用于界定对照范围。[SpotGPU](https://www.usenix.org/conference/osdi26/presentation/li-suyi) [HPC 预印本](https://doi.org/10.21203/rs.3.rs-9372280/v1)
- PAI v2020 字段字典和数据版本见 [数据说明](DATA.md)。OpenAI 的 2021 年工程报告用作运行背景，不提供本实验的作业时长、拓扑或提升率。[原始工程报告](https://openai.com/index/scaling-kubernetes-to-7500-nodes/)
