# MO RBAC and organization scope notes

Planning reference only. These levels are **proposed**, not active authorization rules. The shared RBAC tables have no workflow level or reporting hierarchy. MO currently implements only the `MANAGER` and `DIRECTOR` workflow ranks.

## Position groups and proposed operations levels

| Proposed MO level (highest first) | Capability group | Mapped position IDs | Position titles |
| --- | --- | --- | --- |
| 1 | `EXECUTIVE` | 7 | General Manager |
| 2 | `REGIONAL_DIRECTOR` | 1, 5, 26 | Director; Deputy Director; Operations Manager, Region 1 |
| 3 | `DISTRICT_MANAGER` | 2, 6 | District Manager; Deputy District Manager |
| 4 | `PATROL_HEAD` | 3 | Head of Patrol and Coordination |
| 5 | `PATROL_OFFICER` | 4 | Patrol and Coordination Officer |

The Chairperson/CEO (position 9), Managing Director (10), Deputy Managing Director (11), and Assistant Managing Director (12) are above these titles in the discussed organization view, but have **no current PRMS mapping**. Other generic General Manager and Director positions (13–17) are also unmapped. A matching title must not grant a capability group.

## Other mapped groups

| Capability group | Mapped position IDs | Titles |
| --- | --- | --- |
| `MOVEMENT_CENTRAL_A` | 18 | Manager |
| `MOVEMENT_CENTRAL_AB` | 20, 22 | Supervisor; Officer |

Positions 18, 20, and 22 are generic titles used across administration, service contracts, regional operations, and other departments in the test data. These groups alone do not identify a reporting branch. `MOVEMENT_CENTRAL_AB` also cannot distinguish Supervisor from Officer for a separate approval level.

## Requested position and group tree

This is a planning view combining position titles, current RBAC groups, and **proposed** MO levels. It is not a verified person-to-person reporting chart. Positions 18, 20, and 22 occur across several departments; their placement on both branches below illustrates that reuse rather than two distinct RBAC mappings.

```text
Chairperson / CEO                     position 9  → NO GROUP
└── Managing Director                 position 10 → NO GROUP
    └── Deputy Managing Director      position 11 → NO GROUP
        │
        ├── Operations
        │   ├── General Manager       position 7  → EXECUTIVE
        │   │                                         proposed MO level 1
        │   ├── Director / Deputy /
        │   │   Region 1 Operations Manager
        │   │   positions 1, 5, 26                → REGIONAL_DIRECTOR
        │   │                                         proposed MO level 2
        │   ├── District Manager / Deputy
        │   │   positions 2, 6                    → DISTRICT_MANAGER
        │   │                                         proposed MO level 3
        │   ├── Patrol Head          position 3   → PATROL_HEAD
        │   │                                         proposed MO level 4
        │   └── Patrol Officer       position 4   → PATROL_OFFICER
        │                                             proposed MO level 5
        │
        ├── Administration departments
        │   ├── Manager              position 18  → MOVEMENT_CENTRAL_A
        │   └── Supervisor / Officer positions 20, 22
        │                                        → MOVEMENT_CENTRAL_AB
        │
        └── Service contracts and other departments
            ├── Manager              position 18  → MOVEMENT_CENTRAL_A
            └── Supervisor / Officer positions 20, 22
                                             → MOVEMENT_CENTRAL_AB
```

Use a current active `rbac_position_mapping` row (`consumer_key='PRMS'`, `semantic_version=1`, `state=1`, `ended_at IS NULL`) to resolve a position's group. The application defines what a supported group may do and applies the employee's field, department, and division scope. Missing, ambiguous, or unsupported mappings do not grant access. Do not infer permissions from title text or the proposed levels above.

Source snapshots: `database/test/2027.db`, `database/test/rbac_capability_groups_202612171448.csv`, `database/test/rbac_position_mapping_202612171448.csv`, and `รายชื่อพนักงาน ออฟฟิศ วันที่ 9.12.69.xlsx` supplied for review.
