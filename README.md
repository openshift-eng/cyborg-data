# cyborg-data

Organizational data access library with O(1) lookups for employee, team, organization, pillar, and team group queries.

Available in Go and Python with identical APIs.

## Quick Start

### Go

```bash
go get github.com/openshift-eng/cyborg-data/go
```

```go
import orgdatacore "github.com/openshift-eng/cyborg-data/go"

service := orgdatacore.NewService()
// Load from GCS or custom data source
employee := service.GetEmployeeByUID("user123")
```

See [go/README.md](go/README.md) for full documentation.

### Python

```bash
pip install -e .
# With GCS support:
pip install -e ".[gcs]"
```

```python
from orgdatacore import Service

service = Service()
# Load from GCS or custom data source
employee = service.get_employee_by_uid("user123")
```

See [python/README.md](python/README.md) for full documentation.

## Ownership lookup

Use a service loaded from the internal comprehensive index. The Python sync and async services and Go client use the same search rules.

```python
from orgdatacore import MatchKind

for hit in service.find_coverage("networking", fuzzy=True):
    if hit.match == MatchKind.SUGGESTION:
        print("Did you mean", hit.entry.area, "?")
    elif not hit.ended:
        print(hit.team, hit.entry, hit.review_state, hit.owner_location)
```

```go
for _, hit := range service.FindCoverage("networking", false) {
    if !hit.Ended {
        fmt.Println(hit.Team, hit.Entry, hit.ReviewState, hit.OwnerLocation)
    }
}
```

- Search scans coverage in the loaded snapshot. All words must occur in a single area name or a single alias, ignoring case and word order. A query for `Gateway` matches `Gateway API`. `net` does not match `networking`. Active assignments come first. Exact names and aliases rank above word matches in each group.
- Python defaults to `fuzzy=False`. Pass `True` in Python or `true` in Go to append suggestions. One word can differ by one insertion, deletion, substitution or adjacent transposition. Both spellings must have at least five characters. Treat suggestions as prompts for clarification.
- Preserve parallel team responsibilities. Follow delegation only when the child has an active assignment sharing an exact name or alias. Otherwise the route identifies the child team to contact.
- Review status is evaluated in UTC per query. A confirmation covers its calendar quarter. The next quarter is due, then overdue. Missing or future reviews are unconfirmed. Keep overdue contacts visible with a warning. An explicit end date is inclusive. After that date the contact is historical.
- Contact locations come from employee lookups in the same snapshot. Either region or time zone can be missing. Indexes without coverage and PII-free indexes yield no matches. Keep results internal.

## Repository Structure

```
cyborg-data/
├── go/                     # Go implementation
│   ├── service.go          # Core service
│   ├── types.go            # Data structures
│   ├── example/            # Examples
│   └── README.md
│
├── python/                 # Python implementation
│   ├── orgdatacore/        # Package source
│   ├── tests/
│   └── README.md
│
├── testdata/               # Shared test fixtures
└── Makefile                # Build orchestration
```

## Architecture

All organizational relationships are pre-computed during indexing. No tree traversals at query time.

```
Data Source (GCS) → LoadFromDataSource() → In-memory indexes → O(1) queries
```

### Performance

| Operation | Complexity |
|-----------|------------|
| GetEmployeeByUID | O(1) |
| GetEmployeeBySlackID | O(1) |
| GetEmployeeByGitHubID | O(1) |
| GetTeamsForUID | O(1) |
| IsEmployeeInTeam | O(n) where n = user's teams |
| GetEmployeeByEmail | O(n) where n = employees |

## Build Commands

```bash
# Test both implementations
make test

# Lint both
make lint

# Build both
make build
```

### Go

```bash
cd go
make test              # Run tests
make test-with-gcs     # With GCS support
make examples          # Build examples
make bench             # Benchmarks
```

### Python

```bash
cd python
pytest                          # Run tests
pytest --cov=orgdatacore        # With coverage
ruff check .                    # Lint
ruff format .                   # Format
```

## API

Both implementations provide identical interfaces:

### Employee Queries
- `GetEmployeeByUID(uid)` / `get_employee_by_uid(uid)`
- `GetEmployeeBySlackID(slackID)` / `get_employee_by_slack_id(slack_id)`
- `GetEmployeeByGitHubID(githubID)` / `get_employee_by_github_id(github_id)`
- `GetManagerForEmployee(uid)` / `get_manager_for_employee(uid)`

### Entity Queries
- `GetTeamByName(name)` / `get_team_by_name(name)`
- `GetOrgByName(name)` / `get_org_by_name(name)`
- `GetPillarByName(name)` / `get_pillar_by_name(name)`
- `GetTeamGroupByName(name)` / `get_team_group_by_name(name)`

### Membership Queries
- `GetTeamsForUID(uid)` / `get_teams_for_uid(uid)`
- `GetTeamMembers(teamName)` / `get_team_members(team_name)`
- `IsEmployeeInTeam(uid, teamName)` / `is_employee_in_team(uid, team_name)`
- `IsEmployeeInOrg(uid, orgName)` / `is_employee_in_org(uid, org_name)`
- `GetUserOrganizations(slackUserID)` / `get_user_organizations(slack_user_id)`

### Enumeration
- `GetAllEmployeeUIDs()` / `get_all_employee_uids()`
- `GetAllTeamNames()` / `get_all_team_names()`
- `GetAllOrgNames()` / `get_all_org_names()`
- `GetAllPillarNames()` / `get_all_pillar_names()`
- `GetAllTeamGroupNames()` / `get_all_team_group_names()`

## Data Sources

### GCS (Google Cloud Storage)
- Go: Build with `-tags gcs`
- Python: Install with `pip install -e ".[gcs]"`
- Supports hot-reload via `Watch()`

### Custom Sources
Implement the `DataSource` interface for other backends (S3, Azure, HTTP, etc.).

## Data Format

JSON format generated by Python `orglib` in the cyborg project:

```json
{
  "metadata": { "generated_at": "...", "total_employees": 100 },
  "lookups": {
    "employees": { "uid": { ... } },
    "teams": { "team_name": { ... } },
    "orgs": { "org_name": { ... } },
    "pillars": { "pillar_name": { ... } },
    "team_groups": { "team_group_name": { ... } }
  },
  "indexes": {
    "membership": { ... },
    "slack_id_mappings": { ... },
    "github_id_mappings": { ... }
  }
}
```

## Contributing

When adding features, update both Go and Python implementations to maintain API parity.

- [Go documentation](go/README.md)
- [Python documentation](python/README.md)
- [CLAUDE.md](CLAUDE.md) - AI assistant guidance

## License

Apache 2.0
