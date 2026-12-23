Searched "Product-Process-Resource" OR "Product, Process, and Resource" digital twin skill capability 2022 2023 2024 2025 DOI journal
Searched "Capability-Skill-Service" CSS model Köcher OR Plattform Industrie 4.0 PPR manufacturing DOI 2022 2023 2024
Searched "PPR" "process planning" "digital twin" OR "ontology" OR "knowledge graph" 2023 2024 2025 "Journal of Manufacturing Systems" OR "Robotics and Computer-Integrated Manufacturing" DOI
Searched "Product-Process-Resource" OR "PPR" "large language model" OR "LLM" manufacturing process planning 2024 2025 DOI
Searched "Meixner" "PPR" "Product-Process-Resource" DSL OR "domain-specific language" OR "modeling" 2021 2022 2023 2024 DOI
Searched "From framework to industrial implementation: the digital twin in process planning" authors DOI 2023 2024
Searched "Kristof Meixner" "PPR" OR "Product-Process-Resource" 2023 2024 2025 journal DOI

PPR 并没有过时，相反，近几年（2021–2025）它在工业 4.0 / 数字孪生 / 工艺规划领域演进出了几个非常主流的**新参考框架**。如果你觉得 2009 年的 Schleipen 论文太早，完全可以用近年的代表性框架和顶刊论文来替代或衔接。

按演进方向整理了 4 条主线，以下文献的作者、期刊与 DOI 均已检索核对：

---

### 1. 最权威的新框架：CSS（Capability–Skill–Service）参考模型（2022–2024）
德国工业 4.0 平台（Plattform Industrie 4.0）工作组在 PPR 基础上推出的新一代标准参考模型，核心是将资源侧的能力细分为**能力（Capability，能做什么）—技能（Skill，怎么执行）—服务（Service，对外调用接口）**，用来解耦产品工艺需求与底层设备实现。这与你论文中“设备行为契约 + 工艺调用”的思路高度一致，而且第一作者就是你正文里已经多次引用的 Köcher。

- **Köcher A, Belyaev A, Hermann J, et al.** *A reference model for common understanding of capabilities and skills in manufacturing*[J]. **at – Automatisierungstechnik**, 2023, 71(2): 94–104.
  - DOI: https://doi.org/10.1515/auto-2022-0117 （arXiv 预印本: https://doi.org/10.48550/arXiv.2209.09632 ）
  - **为什么推荐**：直接可以把 PPR 升级引用到 **PPR + CSS**，既权威又新，还能顺滑衔接你已有的 Köcher [11][14][17] 文献。

---

### 2. PPR 与领域专用语言（PPR DSL）结合（2021–2024）
维也纳工业大学（TU Wien）Meixner 与 Biffl 课题组专门围绕 **PPR + DSL** 做了系列研究，探讨如何用领域语言统一表达产品、工艺、资源之间的约束与可变性（Variability），与你第二章“契约化建模 + 工艺 DSL”的定位非常贴近。

- **Meixner K, Feichtinger K, Fadhlillah H S, et al.** *Variability modeling of products, processes, and resources in cyber-physical production systems engineering*[J]. **Journal of Systems and Software**, 2024: 112007.
  - DOI: https://doi.org/10.1016/j.jss.2024.112007
- **Meixner K, Rinker F, Marcher H, et al.** *A Domain-Specific Language for Product-Process-Resource Modeling*[C]//**2021 26th IEEE ETFA**, 2021.
  - DOI: https://doi.org/10.1109/ETFA45728.2021.9613674
  - **为什么推荐**：2024 年这篇发在软件工程顶级期刊 JSS 上，专门讲信息物理生产系统（CPPS）的 PPR 建模与变更复用，非常适合用来引出你的 2.2 节以及 2.3.2 的“复用与变更成本分析”。

---

### 3. PPR 在数字孪生与工艺规划中的落地（2023–2024）
近年研究重点从“静态 PPR 数据交换（AutomationML）”转向“**面向数字孪生工艺规划的动态 PPR 知识建模**”，把工件状态、工艺约束与设备能力关联起来做自动匹配。

- **Schmid S B.** *From framework to industrial implementation: the digital twin in process planning*[J]. **Journal of Intelligent Manufacturing**, 2024 (Online 2023), 35(8): 3793–3813.
  - DOI: https://doi.org/10.1007/s10845-023-02268-0
  - **为什么推荐**：明确在数字孪生工艺规划中结合 PPR 本体与资源技能（Resource Skills）进行能力匹配，正好帮你把第二章的建模和第三章的工艺规划串起来。

---

### 4. 前沿延伸：自然语言 / LLM 驱动的工艺规划（2025）
和你整篇论文的题目（自然语言驱动的数字孪生车间工艺规划与程序生成）直接呼应，可同时用于 1.2 节综述或 2.2 节动机铺垫：

- **Ni M, Wang T, Leng J, Chen C, Cheng L.** *A large language model-based manufacturing process planning approach under industry 5.0*[J]. **International Journal of Production Research**, 2025.
  - DOI: https://doi.org/10.1080/00207543.2025.2469285
  - **内容**：提出基于大语言模型的自适应工艺管理方法（LLMAPM），将自然语言需求分解并合成为结构化工艺流与状态机。

---

### 论文中的引用搭配建议

在 2.2 节开头引入三元建模框架时，**不需要依赖 2009 年那篇**，直接用 **2023 年 CSS 模型 + 2024 年 PPR 建模 / 数字孪生工艺规划** 组合即可，显得非常前沿：

> 面向柔性制造与数字孪生车间的工程建模，近年研究普遍沿用产品—工艺—资源（PPR）三视角划分，并在工业 4.0 参考架构中进一步演化为能力—技能—服务（CSS）模型[Köcher2023]，以解耦产品工艺需求与设备底层实现[Meixner2024, Schmid2024]。然而，现有模型多偏重静态工程数据交换与高层能力匹配，缺少面向三维物理仿真的可执行契约与运行时状态核验机制。为此，本节从资源、工艺与产品三个维度建立可执行领域模型：……

这样写，既交代了公认的学术前沿（PPR → CSS），又自然地托出了你**“面向三维物理仿真、可判定、可验收”**的创新增量。