# Lean 证明的含义与覆盖范围

工具链固定为 Lean 4.19.0，只依赖随该版本发布的 Std。lake 构建库和差分可执行文件。以整数秒和单次串行调度为抽象，设备所有者是“每个物理槽位至多一个作业”的函数。合法初始状态在物理容量之外为空。

| 已检查的命题 | 假设、状态变化 | Python 对应 |
|---|---|---|
| rejected、wholeGang、untouched | 候选卡号须互异、数量等于正宽度、同域、在界内且全为空闲。拒绝时原账本不变。接受时指定卡全部转给同一作业，其余槽位保持。 | scheduler.Planner.launch 先检查完整元组，然后提交本次整数槽位写入。拒绝对应赋值前抛出 AssertionError。域由 grants 中的卡号确定。 |
| currentOwnerPreserved、outsideRemainsEmpty、physicalQuota | 新授权不能改写非空所有者。从合法状态出发，不能占用物理容量以外的卡。有效编号上的占用数至多等于容量。 | owner 数组与域划分、回放中每个事件的占用恒等式、独立逐槽区间审计。这里的配额是物理卡数。租户公平由回放测量。 |
| predictedHandoff | 上估计覆盖实际剩余运行，读写成本有界，并且准入测试成立，则执行加读写可在预约时刻前完成。 | fits_gate 的整数判定，old 标志把计算与恢复预算乘二。脚本逐项比较布尔结果。 |
| earliestFilter | 最快服务需求加到达时刻是完成时刻的下界。 | replay.clairvoyant_bound 的截止点筛选。 |
| discountCover、discountSublist、capacityCertificate | 完成集合是合格集合的子序列，总最低 GPU 秒数不超出预算。取第一个超预算的成本 q，所有候选的折扣为 max(0,q−cost)。若预算与折扣之和小于 (k+1)q，则至多完成 k 个。所有候选都可容纳时直接使用候选数。 | audit.py 从逐作业与逐段日志重建成本，检查所选多重子集、容量及证书不等式。全部 336 个主策略日通过。 |

由于 Python 和 Lean 使用同一物理约束和预算判定，差分程序可以将相同有限输入逐项送入两个实现。账本测试遍历四张卡的所有已占掩码、候选掩码、两个域与宽度 1–3，共 1,536 项。时长门槛覆盖 2,592 个包含等号、零开销和老化的组合。Python 单测另覆盖重复卡号、跨域、负索引、越界、真实时长超限、原有作业失约和不可调度宽度。

在项目根目录运行 [验证脚本](../scripts/verify_formal.py)，或在此目录直接执行：

```sh
lake build
lake env lean Gang.lean
```

[公理报告](../logs/lean-axioms.log) 包含全部 11 项输出，实际依赖的内核公理只有 propext、Quot.sound，其中 earliestFilter 无公理依赖。[构建记录](../logs/lean-build.log) 和 [差分结果](../results/formal.json) 记录工具链与检查规模。

被借用卡上的可靠保存和限时退出归仿真环境实现。证明覆盖串行授权与有条件的交接，没有给出分布式事务实现或宽作业无饥饿定理。原有占用者时长可任意低估、容量小于请求宽度或无限到达时，均不能由准入门槛推出普遍等待上界。
