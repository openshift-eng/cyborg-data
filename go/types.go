package orgdatacore

import (
	"encoding/json"
	"fmt"
	"time"
)

// Employee represents an employee in the organizational data
type Employee struct {
	UID             string `json:"uid"`
	FullName        string `json:"full_name"`
	Email           string `json:"email"`
	JobTitle        string `json:"job_title"`
	SlackUID        string `json:"slack_uid,omitempty"`
	GitHubID        string `json:"github_id,omitempty"`
	RhatGeo         string `json:"rhat_geo,omitempty"`
	CostCenter      int    `json:"cost_center,omitempty"`
	ManagerUID      string `json:"manager_uid,omitempty"`
	IsPeopleManager bool   `json:"is_people_manager,omitempty"`
	Timezone        string `json:"timezone,omitempty"`
}

// SlackConfig contains Slack channel and alias configuration
type SlackConfig struct {
	Channels []ChannelInfo `json:"channels,omitempty"`
	Aliases  []AliasInfo   `json:"aliases,omitempty"`
}

// ChannelInfo represents a Slack channel configuration
type ChannelInfo struct {
	Channel     string   `json:"channel"`
	ChannelID   string   `json:"channel_id,omitempty"`
	Description string   `json:"description,omitempty"`
	Types       []string `json:"types,omitempty"`
}

// AliasInfo represents a Slack alias configuration
type AliasInfo struct {
	Alias       string `json:"alias"`
	Description string `json:"description,omitempty"`
}

// RoleInfo represents a role assignment with associated people
type RoleInfo struct {
	People      []string `json:"people"`
	Roles       []string `json:"roles"`
	Description string   `json:"description,omitempty"`
}

// JiraInfo represents Jira project/component configuration
type JiraInfo struct {
	Project     string   `json:"project,omitempty"`
	Component   string   `json:"component,omitempty"`
	Description string   `json:"description,omitempty"`
	View        string   `json:"view,omitempty"`
	Types       []string `json:"types,omitempty"`
}

// RepoInfo represents GitHub repository configuration
type RepoInfo struct {
	Repo        string   `json:"repo_name,omitempty"`
	Description string   `json:"description,omitempty"`
	Tags        []string `json:"tags,omitempty"`
	Path        string   `json:"path,omitempty"`
	Roles       []string `json:"roles,omitempty"`
	Branch      string   `json:"branch,omitempty"`
	Types       []string `json:"types,omitempty"`
}

// EmailInfo represents an email configuration
type EmailInfo struct {
	Address     string `json:"address"`
	Name        string `json:"name,omitempty"`
	Description string `json:"description,omitempty"`
}

// ResourceInfo represents a resource/documentation link
type ResourceInfo struct {
	Name        string `json:"name"`
	URL         string `json:"url,omitempty"`
	Description string `json:"description,omitempty"`
}

// EscalationContactInfo represents an escalation contact for incident response
type EscalationContactInfo struct {
	Name        string `json:"name"`
	URL         string `json:"url,omitempty"`
	Description string `json:"description,omitempty"`
}

// ContextItemInfo represents an authoritative document pointer
type ContextItemInfo struct {
	Types        []string `json:"types,omitempty"`
	Name         string   `json:"name"`
	Description  string   `json:"description,omitempty"`
	URL          string   `json:"url,omitempty"`
	Owner        string   `json:"owner,omitempty"`
	Inheritance  string   `json:"inheritance,omitempty"`
	SourceEntity string   `json:"source_entity,omitempty"`
	SourceType   string   `json:"source_type,omitempty"`
}

// ComponentOwnerInfo represents an entity that owns a component, with ownership types
type ComponentOwnerInfo struct {
	Name           string   `json:"name"`
	Type           string   `json:"type"`
	OwnershipTypes []string `json:"ownership_types"`
}

// ComponentOwnership represents a component owned by a team, with ownership types
type ComponentOwnership struct {
	Component      string   `json:"component"`
	OwnershipTypes []string `json:"ownership_types"`
}

// ComponentRoleInfo represents component ownership information
type ComponentRoleInfo struct {
	Component string   `json:"component"`
	Types     []string `json:"types"`
}

// ParentInfo represents parent reference for hierarchy traversal
type ParentInfo struct {
	Name string `json:"name"`
	Type string `json:"type"`
}

// Team represents a team in the organizational data
type Team struct {
	UID         string      `json:"uid"`
	StableID    string      `json:"stable_id,omitempty"`
	Name        string      `json:"name"`
	TabName     string      `json:"tab_name,omitempty"`
	Description string      `json:"description,omitempty"`
	GitURL      string      `json:"git_url,omitempty"`
	FilePath    string      `json:"file_path,omitempty"`
	Type        string      `json:"type"`
	Parent      *ParentInfo `json:"parent,omitempty"`
	ParentID    string      `json:"parent_id,omitempty"`
	Group       Group       `json:"group"`
}

// Group contains group metadata and configuration
type Group struct {
	Type                  GroupType               `json:"type"`
	ResolvedPeopleUIDList []string                `json:"resolved_people_uid_list"`
	Slack                 *SlackConfig            `json:"slack,omitempty"`
	Roles                 []RoleInfo              `json:"resolved_roles,omitempty"`
	Jiras                 []JiraInfo              `json:"jiras,omitempty"`
	Repos                 []RepoInfo              `json:"repos,omitempty"`
	Keywords              []string                `json:"keywords,omitempty"`
	Emails                []EmailInfo             `json:"emails,omitempty"`
	Resources             []ResourceInfo          `json:"resources,omitempty"`
	Escalation            []EscalationContactInfo `json:"escalation,omitempty"`
	ComponentRoles        []string                `json:"component_roles,omitempty"`
	Context               []ContextItemInfo       `json:"context,omitempty"`
	ResolvedContext       []ContextItemInfo       `json:"resolved_context,omitempty"`
}

// GroupType contains group type information
type GroupType struct {
	Name           string   `json:"name"`
	Visualize      bool     `json:"visualize,omitempty"`
	VisualizeGroup []string `json:"visualize_group,omitempty"`
}

// Data represents the comprehensive organizational data structure
type Data struct {
	Metadata Metadata `json:"metadata"`
	Lookups  Lookups  `json:"lookups"`
	Indexes  Indexes  `json:"indexes"`
}

// Metadata contains summary information about the data
type Metadata struct {
	GeneratedAt             string            `json:"generated_at"`
	DataVersion             string            `json:"data_version"`
	TotalEmployees          int               `json:"total_employees"`
	TotalOrgs               int               `json:"total_orgs"`
	TotalTeams              int               `json:"total_teams"`
	PIIFree                 bool              `json:"pii_free,omitempty"`
	ContextTypeDescriptions map[string]string `json:"context_type_descriptions,omitempty"`
}

// Lookups contains the main data objects
type Lookups struct {
	Employees  map[string]Employee  `json:"employees"`
	Teams      map[string]Team      `json:"teams"`
	Orgs       map[string]Org       `json:"orgs"`
	Pillars    map[string]Pillar    `json:"pillars,omitempty"`
	TeamGroups map[string]TeamGroup `json:"team_groups,omitempty"`
	Cohorts    map[string]Cohort    `json:"cohorts,omitempty"`
	Components map[string]Component `json:"components,omitempty"`
}

// Org represents an organization in the organizational data
type Org struct {
	UID         string      `json:"uid"`
	StableID    string      `json:"stable_id,omitempty"`
	Name        string      `json:"name"`
	TabName     string      `json:"tab_name,omitempty"`
	Description string      `json:"description,omitempty"`
	GitURL      string      `json:"git_url,omitempty"`
	FilePath    string      `json:"file_path,omitempty"`
	Type        string      `json:"type"`
	Parent      *ParentInfo `json:"parent,omitempty"`
	ParentID    string      `json:"parent_id,omitempty"`
	Group       Group       `json:"group"`
}

// Pillar represents a pillar in the organizational hierarchy
type Pillar struct {
	UID         string      `json:"uid"`
	StableID    string      `json:"stable_id,omitempty"`
	Name        string      `json:"name"`
	TabName     string      `json:"tab_name,omitempty"`
	Description string      `json:"description,omitempty"`
	GitURL      string      `json:"git_url,omitempty"`
	FilePath    string      `json:"file_path,omitempty"`
	Type        string      `json:"type"`
	Parent      *ParentInfo `json:"parent,omitempty"`
	ParentID    string      `json:"parent_id,omitempty"`
	Group       Group       `json:"group"`
}

// TeamGroup represents a team group in the organizational hierarchy
type TeamGroup struct {
	UID         string      `json:"uid"`
	StableID    string      `json:"stable_id,omitempty"`
	Name        string      `json:"name"`
	TabName     string      `json:"tab_name,omitempty"`
	Description string      `json:"description,omitempty"`
	GitURL      string      `json:"git_url,omitempty"`
	FilePath    string      `json:"file_path,omitempty"`
	Type        string      `json:"type"`
	Parent      *ParentInfo `json:"parent,omitempty"`
	ParentID    string      `json:"parent_id,omitempty"`
	Group       Group       `json:"group"`
}

// Cohort represents a cohort in the organizational hierarchy
type Cohort struct {
	UID         string      `json:"uid"`
	StableID    string      `json:"stable_id,omitempty"`
	Name        string      `json:"name"`
	TabName     string      `json:"tab_name,omitempty"`
	Description string      `json:"description,omitempty"`
	GitURL      string      `json:"git_url,omitempty"`
	FilePath    string      `json:"file_path,omitempty"`
	Type        string      `json:"type"`
	Parent      *ParentInfo `json:"parent,omitempty"`
	ParentID    string      `json:"parent_id,omitempty"`
	Group       Group       `json:"group"`
}

// Component represents a component in the organizational data
type Component struct {
	Name            string            `json:"name"`
	Type            string            `json:"type"`
	Visualize       bool              `json:"visualize,omitempty"`
	VisualizeGroup  []string          `json:"visualize_group,omitempty"`
	Description     string            `json:"description,omitempty"`
	GitURL          string            `json:"git_url,omitempty"`
	FilePath        string            `json:"file_path,omitempty"`
	Parent          *ParentInfo       `json:"parent,omitempty"`
	ParentPath      string            `json:"parent_path,omitempty"`
	Repos           []RepoInfo        `json:"repos,omitempty"`
	Jiras           []JiraInfo        `json:"jiras,omitempty"`
	Resources       []ResourceInfo    `json:"resources,omitempty"`
	ReposList       []string          `json:"repos_list,omitempty"`
	Context         []ContextItemInfo `json:"context,omitempty"`
	ResolvedContext []ContextItemInfo `json:"resolved_context,omitempty"`
}

// UnmarshalJSON supports both flat and nested component formats.
// The indexer writes type/repos/jiras under a nested "component" key;
// this method reads top-level fields first, then merges from the nested
// object if present (filling in any fields not already set).
func (c *Component) UnmarshalJSON(data []byte) error {
	type Alias Component
	aux := &struct {
		*Alias
		Nested json.RawMessage `json:"component,omitempty"`
		// Shadow the alias fields so top-level key presence can be tracked:
		// nil means the key was absent, which is what tells an explicit
		// `visualize: false` / `visualize_group: []` apart from an omitted key.
		Visualize      *bool     `json:"visualize,omitempty"`
		VisualizeGroup *[]string `json:"visualize_group,omitempty"`
	}{
		Alias: (*Alias)(c),
	}

	if err := json.Unmarshal(data, aux); err != nil {
		return err
	}
	if aux.Visualize != nil {
		c.Visualize = *aux.Visualize
	}
	if aux.VisualizeGroup != nil {
		c.VisualizeGroup = *aux.VisualizeGroup
	}

	if err := json.Unmarshal(data, aux); err != nil {
		return err
	}

	if len(aux.Nested) > 0 {
		var nested struct {
			Type            json.RawMessage   `json:"type,omitempty"`
			Repos           []RepoInfo        `json:"repos,omitempty"`
			Jiras           []JiraInfo        `json:"jiras,omitempty"`
			Resources       []ResourceInfo    `json:"resources,omitempty"`
			ReposList       []string          `json:"repos_list,omitempty"`
			Context         []ContextItemInfo `json:"context,omitempty"`
			ResolvedContext []ContextItemInfo `json:"resolved_context,omitempty"`
		}
		if err := json.Unmarshal(aux.Nested, &nested); err != nil {
			return err
		}

		if len(nested.Type) > 0 {
			// Try object form: {"name": "team", "visualize": ..., ...}.
			// Visualization settings are decoded independently of the type
			// name, so a top-level "type" does not drop them. Nested values
			// only apply when the corresponding top-level key is absent.
			var typeName struct {
				Name           string   `json:"name"`
				Visualize      bool     `json:"visualize"`
				VisualizeGroup []string `json:"visualize_group"`
			}
			objErr := json.Unmarshal(nested.Type, &typeName)
			if objErr == nil {
				if c.Type == "" {
					c.Type = typeName.Name
				}
				if aux.Visualize == nil {
					c.Visualize = typeName.Visualize
				}
				if aux.VisualizeGroup == nil {
					c.VisualizeGroup = typeName.VisualizeGroup
				}
			} else {
				// Try string form: "team". Validity is checked regardless of
				// whether the type is already set: a nested type that is neither
				// a valid object nor a valid string is a decoding error, not
				// something to silently drop.
				var typeStr string
				if strErr := json.Unmarshal(nested.Type, &typeStr); strErr != nil {
					return fmt.Errorf("decoding nested component type %s: %w", string(nested.Type), objErr)
				}
				if typeStr != "" && c.Type == "" {
					c.Type = typeStr
				}
			}
		}
		if len(nested.Repos) > 0 && len(c.Repos) == 0 {
			c.Repos = nested.Repos
		}
		if len(nested.Jiras) > 0 && len(c.Jiras) == 0 {
			c.Jiras = nested.Jiras
		}
		if len(nested.Resources) > 0 && len(c.Resources) == 0 {
			c.Resources = nested.Resources
		}
		if len(nested.ReposList) > 0 && len(c.ReposList) == 0 {
			c.ReposList = nested.ReposList
		}
		if len(nested.Context) > 0 && len(c.Context) == 0 {
			c.Context = nested.Context
		}
		if len(nested.ResolvedContext) > 0 && len(c.ResolvedContext) == 0 {
			c.ResolvedContext = nested.ResolvedContext
		}
	}

	return nil
}

// Indexes contains pre-computed lookup tables
type Indexes struct {
	Membership         MembershipIndex                 `json:"membership"`
	SlackIDMappings    SlackIDMappings                 `json:"slack_id_mappings"`
	GitHubIDMappings   GitHubIDMappings                `json:"github_id_mappings,omitempty"`
	Jira               JiraIndex                       `json:"jira,omitempty"`
	ComponentOwnership map[string][]ComponentOwnerInfo `json:"component_ownership,omitempty"`
}

// SlackIDMappings contains Slack ID to UID mappings
type SlackIDMappings struct {
	SlackUIDToUID map[string]string `json:"slack_uid_to_uid"`
}

// GitHubIDMappings contains GitHub ID to UID mappings
type GitHubIDMappings struct {
	GitHubIDToUID map[string]string `json:"github_id_to_uid"`
}

// MembershipIndex represents the membership index structure
type MembershipIndex struct {
	MembershipIndex map[string][]MembershipInfo `json:"membership_index"`
}

// MembershipInfo represents a membership entry with name and type
type MembershipInfo struct {
	Name     string `json:"name"`
	Type     string `json:"type"`
	StableID string `json:"stable_id,omitempty"`
}

// HierarchyPathEntry represents a single entry in a hierarchy path
type HierarchyPathEntry struct {
	Name     string `json:"name"`
	Type     string `json:"type"`
	StableID string `json:"stable_id,omitempty"`
}

// HierarchyNode represents a node in the descendants tree with nested children
type HierarchyNode struct {
	Name     string          `json:"name"`
	Type     string          `json:"type"`
	StableID string          `json:"stable_id,omitempty"`
	Children []HierarchyNode `json:"children"`
}

// JiraOwnerInfo represents an entity that owns a Jira project/component
type JiraOwnerInfo struct {
	Name string `json:"name"`
	Type string `json:"type"`
}

// JiraIndex contains Jira project/component to team mappings
// Structure: project -> component -> list of owner entities
// Special key "_project_level" indicates project-level ownership
// Note: In JSON, projects are directly under indexes.jira (no wrapper object)
type JiraIndex map[string]map[string][]JiraOwnerInfo

// JiraOwnership represents a project/component ownership entry
type JiraOwnership struct {
	Project   string `json:"project"`
	Component string `json:"component"`
}

// DataVersion tracks the version of loaded data for hot reload
type DataVersion struct {
	LoadTime      time.Time
	ConfigMaps    map[string]string // ConfigMap name -> checksum/version
	OrgCount      int
	EmployeeCount int
}
