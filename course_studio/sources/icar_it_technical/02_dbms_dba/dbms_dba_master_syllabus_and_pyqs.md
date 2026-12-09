# Subject 01: DBMS & Database Administration (DBA) — Master Exam Syllabus & PYQ Bank
**Target Exams:** ICAR ASRB T-3 / T-4 (IT Group J: Units 3 & 9) · IBPS SO IT · NIELIT / NIC Scientist-B · UGC NET CS · GATE CS 2027

---

## Unit-by-Unit Master Curriculum (Zero to Exam Level)

### Chapter 1: 3-Schema Architecture, Data Independence & Keys
- **3-Level ANSI/SPARC Architecture:**
  - *External Level (View):* End-user SQL views / partial slices.
  - *Conceptual Level (Logical):* Full table schemas, constraints, relationships.
  - *Physical Level (Internal):* B+ Tree files, blocks, compression, disk pages.
- **Data Independence (Top Exam Favorite!):**
  - *Logical Data Independence:* Change Conceptual schema without rewriting External views (HARDER to achieve!).
  - *Physical Data Independence:* Change storage indexes / SSD pages without changing Conceptual schema (EASIER to achieve!).
- **Key Hierarchy:**
  - `Super Key` (uniquely identifies tuple; may have extra redundant columns)
  - `Candidate Key` (minimal Super Key — removing any attribute loses uniqueness!)
  - `Primary Key` (one chosen Candidate Key; **NEVER NULL**, unique)
  - `Alternate Key` (`Candidate Keys - Primary Key`)
  - `Foreign Key` (references Primary/Candidate Key of another or same table; **CAN be NULL & duplicate!**)
- **Tiered PYQs:**
  - **Tier 1 (ICAR/IBPS):** Can a Primary Key contain NULL? (`No!`, Entity Integrity). Can a Foreign Key contain NULL? (`Yes!`, Referential Integrity allows NULL unless `NOT NULL` set).
  - **Tier 2 (UGC NET):** If relation `R` has `n` attributes and `A` is the only candidate key attribute (`1` attr), how many Super Keys exist? (`2^(n-1)`!).

### Chapter 2: ER Modeling, Weak Entities & Cardinality Reduction
- **Symbols:** Entity (`Rectangle`), Weak Entity (`Double Rectangle`), Attribute (`Oval`), Derived (`Dashed Oval`), Multivalued (`Double Oval`), Identifying Relationship (`Double Diamond`).
- **Cardinality -> Minimum Tables Formula (Direct Numerical PYQ!):**
  - `1:1` (Total participation on both -> `1` merged table; partial -> `2` tables).
  - `1:N` (One side -> Many side: absorb foreign key into the **N-side**; minimum `2` tables!).
  - `M:N` (**MUST build a separate 3rd junction table** carrying primary keys of both ends + relationship attributes -> minimum `3` tables!).
  - **Weak Entity Rule:** Always has **Total Participation** (`Double Line`) with identifying strong entity via **Partial Key** (`Dashed Underline`).

### Chapter 3: Relational Algebra, Calculus & Division Traps
- **Procedural (`Relational Algebra`) vs Non-Procedural (`TRC` / `DRC`):**
  - Basic (`5` fundamental): `σ` (Select rows), `π` (Project columns, **auto-removes duplicates unlike SQL `SELECT`!**), `×` (Cartesian Product), `∪` (Union), `−` (Set Difference).
  - Derived: `⋈` (Natural Join), `∩` (Intersection), `÷` (Division -> `"FOR ALL"` / Universal quantifier queries like *"Find students enrolled in ALL courses"*!).
- **Relational Algebra Output Bounds (Tier 3 GATE Classic!):**
  - If `|R| = m`, `|S| = n`:
    - `R ⋈ S` max rows when `R ∩ S` is super key of neither = `m × n`; if `R ∩ S` is Foreign Key from `R -> S`, max = `m`!
    - Minimum rows of any Join = `0`.

### Chapter 4: Functional Dependencies, Closures & BCNF
- **Attribute Closure (`X+`):** Start with `X`, repeatedly add RHS if LHS ⊆ current set. If `X+` = all attributes, `X` is a **Super Key**.
- **Normal Forms Ladder (Most Asked Topic Across All 5 Exams!):**
  - `1NF`: Atomic values only (no multi-valued / nested arrays).
  - `2NF`: `1NF` + No **Partial Dependency** (`Proper subset of Candidate Key -> Non-Prime attribute`). *Shortcut:* If every Candidate Key has `1` attribute, table is **automatically in 2NF**!
  - `3NF`: `2NF` + No **Transitive Dependency**. For every `X -> Y`: `X` is Super Key **OR** `Y` is Prime attribute (part of ANY candidate key!).
  - `BCNF`: For EVERY non-trivial `X -> Y`: **`X` MUST be a Super Key**!
  - **Golden Shortcuts:**
    - Any relation with only **2 attributes** (`R(A,B)`) is **ALWAYS in BCNF**!
    - `3NF` decomposition is **ALWAYS** Lossless + Dependency Preserving.
    - `BCNF` decomposition is **ALWAYS** Lossless, **MAY NOT** preserve all dependencies (`Dependency Preservation NOT guaranteed`!).

### Chapter 5: SQL Mastery, Joins, Nulls & Subqueries
- **SQL Query Execution Order (Interview + MCQ Gold!):**
  `FROM / JOIN` -> `WHERE` -> `GROUP BY` -> `HAVING` -> `SELECT` -> `DISTINCT` -> `ORDER BY` -> `LIMIT`
- **CRITICAL Trap (`NULL` Arithmetic & `WHERE` vs `HAVING`):**
  - In SQL, `NULL = NULL` evaluates to `UNKNOWN` (NOT True!). `COUNT(*)` counts `NULL` rows; `COUNT(col)` ignores `NULL`s!
  - `WHERE` filters individual rows **before** grouping (cannot hold aggregates like `SUM()`); `HAVING` filters groups **after** `GROUP BY`.
- **Join Row-Count Rule (`INNER` vs `LEFT` vs `RIGHT` vs `FULL OUTER`):**
  - `Rows(LEFT OUTER) >= Rows(INNER)` always! Unmatched left rows appear once with right columns padded `NULL`.
- **DDL vs DML vs DCL vs TCL:**
  - DDL (`CREATE, ALTER, DROP, TRUNCATE`) -> **Auto-committed** (cannot Rollback!).
  - DML (`INSERT, UPDATE, DELETE`) -> Can Rollback before `COMMIT`. `DELETE` logs row-by-row; `TRUNCATE` resets pages directly (`DDL`, faster, no `WHERE`).
  - DCL (`GRANT, REVOKE`), TCL (`COMMIT, ROLLBACK, SAVEPOINT`).

### Chapter 6: Transactions, ACID, Locks & Serializability
- **ACID Responsibility Map:**
  - **Atomicity:** Recovery Manager (`Undo / Rollback`)
  - **Consistency:** Programmer constraints + DB Engine integrity checks
  - **Isolation:** Concurrency Control Manager (`2PL / Timestamps`)
  - **Durability:** Recovery Manager (`Redo + WAL flushed to disk before COMMIT ack`)
- **Serializability Test:**
  - Conflicting operations on same data `Q` from different transactions `T_i != T_j`: `R-W`, `W-R`, `W-W` (**`R-R` NEVER conflicts!**).
  - Draw **Precedence Graph**: edge `T_i -> T_j` if `T_i` executes conflicting op BEFORE `T_j`.
  - **No Cycle (`DAG`) => Conflict Serializable** (and topologically sort for exact serial order!).
  - **Hierarchy:** `Strict 2PL ⊂ Rigorous/Conflict Serializable ⊂ View Serializable` (`Blind Write` schedules can be View Serializable WITHOUT being Conflict Serializable!).
- **2PL Deadlock Trap:** Basic 2PL guarantees Conflict Serializability, NOT Deadlock Freedom!

### Chapter 7: Indexing (B / B+ Trees) & DBA Backup, WAL & Recovery (ICAR Unit 9!)
- **B+ Tree vs B-Tree (Tier 2 & Tier 3 Favorite):**
  - B+ Tree stores **data pointers ONLY at leaf nodes** + leaves linked via doubly/singly linked list -> **super fast Range Queries** & **higher fan-out (`m`)** in internal nodes -> **shallower tree height = fewer disk I/Os!**
  - Internal Node Order `p`: `p * P_block + (p - 1) * K <= BlockSize`.
- **DBA User Access Control (`ICAR Unit 9`):**
  - **DAC (Discretionary):** `GRANT SELECT ON EMP TO rahul WITH GRANT OPTION` / `REVOKE`.
  - **MAC (Mandatory):** Bell-LaPadula clearance tags (`Top Secret > Secret`).
- **Write-Ahead Logging (`WAL`) + Checkpoints Crash Recovery (`NIELIT/ISRO/ICAR`):**
  - **Undo Rule:** Write old value (`<Ti, X, old_val>`) log to stable disk **before** writing dirty page to disk.
  - **Redo Rule:** Flush `<Ti, COMMIT>` + after-images to stable disk **before** telling app "COMMIT OK".
  - **Crash Log Triage Rule:**
    - If `Ti` committed before crash -> **REDO list** (even if committed before or after `<checkpoint>` unless guaranteed flushed).
    - If `Ti` was active at crash (started, NO `<COMMIT>` / `<ABORT>`) -> **UNDO list**!
  - **Cold Backup** (DB offline, simple, consistent) vs **Hot Backup** (DB online + archive redo logs, 24x7 uptime).
