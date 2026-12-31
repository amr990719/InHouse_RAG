import { emptyApi as api } from "./emptyApi";
const injectedRtkApi = api.injectEndpoints({
  endpoints: (build) => ({
    audit: build.query<AuditApiResponse, AuditApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/admin/audit`,
        params: {
          tenant_id: queryArg.tenantId,
          limit: queryArg.limit,
        },
      }),
    }),
    adminListRequests: build.query<AdminListRequestsApiResponse, AdminListRequestsApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/admin/subscription-requests`,
        params: {
          status: queryArg.status,
        },
      }),
    }),
    adminHandleRequest: build.mutation<AdminHandleRequestApiResponse, AdminHandleRequestApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/admin/subscription-requests/${queryArg.requestId}/handle`,
        method: "POST",
      }),
    }),
    listTenants: build.query<ListTenantsApiResponse, ListTenantsApiArg>({
      query: () => ({ url: `/api/v1/admin/tenants` }),
    }),
    createTenant: build.mutation<CreateTenantApiResponse, CreateTenantApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/admin/tenants`,
        method: "POST",
        body: queryArg.tenantCreate,
      }),
    }),
    getTenant: build.query<GetTenantApiResponse, GetTenantApiArg>({
      query: (queryArg) => ({ url: `/api/v1/admin/tenants/${queryArg.tenantId}` }),
    }),
    addAdmin: build.mutation<AddAdminApiResponse, AddAdminApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/admin/tenants/${queryArg.tenantId}/admins`,
        method: "POST",
        body: queryArg.adminIn,
      }),
    }),
    removeAdmin: build.mutation<RemoveAdminApiResponse, RemoveAdminApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/admin/tenants/${queryArg.tenantId}/admins/${queryArg.userId}`,
        method: "DELETE",
      }),
    }),
    offboard: build.mutation<OffboardApiResponse, OffboardApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/admin/tenants/${queryArg.tenantId}/offboard`,
        method: "POST",
      }),
    }),
    listPayments: build.query<ListPaymentsApiResponse, ListPaymentsApiArg>({
      query: (queryArg) => ({ url: `/api/v1/admin/tenants/${queryArg.tenantId}/payments` }),
    }),
    recordPayment: build.mutation<RecordPaymentApiResponse, RecordPaymentApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/admin/tenants/${queryArg.tenantId}/payments`,
        method: "POST",
        body: queryArg.paymentIn,
      }),
    }),
    setPlan: build.mutation<SetPlanApiResponse, SetPlanApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/admin/tenants/${queryArg.tenantId}/plan`,
        method: "PUT",
        body: queryArg.planIn,
      }),
    }),
    resume: build.mutation<ResumeApiResponse, ResumeApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/admin/tenants/${queryArg.tenantId}/resume`,
        method: "POST",
      }),
    }),
    suspend: build.mutation<SuspendApiResponse, SuspendApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/admin/tenants/${queryArg.tenantId}/suspend`,
        method: "POST",
        body: queryArg.body,
      }),
    }),
    listAgents: build.query<ListAgentsApiResponse, ListAgentsApiArg>({
      query: () => ({ url: `/api/v1/agents` }),
    }),
    createAgent: build.mutation<CreateAgentApiResponse, CreateAgentApiArg>({
      query: (queryArg) => ({ url: `/api/v1/agents`, method: "POST", body: queryArg.agentCreate }),
    }),
    deleteAgent: build.mutation<DeleteAgentApiResponse, DeleteAgentApiArg>({
      query: (queryArg) => ({ url: `/api/v1/agents/${queryArg.agentId}`, method: "DELETE" }),
    }),
    updateAgent: build.mutation<UpdateAgentApiResponse, UpdateAgentApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/agents/${queryArg.agentId}`,
        method: "PATCH",
        body: queryArg.agentUpdate,
      }),
    }),
    testAgent: build.mutation<TestAgentApiResponse, TestAgentApiArg>({
      query: (queryArg) => ({ url: `/api/v1/agents/${queryArg.agentId}/test`, method: "POST" }),
    }),
    authConfig: build.query<AuthConfigApiResponse, AuthConfigApiArg>({
      query: () => ({ url: `/api/v1/auth/config` }),
    }),
    refresh: build.mutation<RefreshApiResponse, RefreshApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/auth/refresh`,
        method: "POST",
        body: queryArg.refreshRequest,
      }),
    }),
    signIn: build.mutation<SignInApiResponse, SignInApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/auth/sign-in`,
        method: "POST",
        body: queryArg.credentials,
      }),
    }),
    signOut: build.mutation<SignOutApiResponse, SignOutApiArg>({
      query: () => ({ url: `/api/v1/auth/sign-out`, method: "POST" }),
    }),
    signUp: build.mutation<SignUpApiResponse, SignUpApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/auth/sign-up`,
        method: "POST",
        body: queryArg.credentials,
      }),
    }),
    deleteChat: build.mutation<DeleteChatApiResponse, DeleteChatApiArg>({
      query: (queryArg) => ({ url: `/api/v1/chats/${queryArg.chatId}`, method: "DELETE" }),
    }),
    getChat: build.query<GetChatApiResponse, GetChatApiArg>({
      query: (queryArg) => ({ url: `/api/v1/chats/${queryArg.chatId}` }),
    }),
    updateChat: build.mutation<UpdateChatApiResponse, UpdateChatApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/chats/${queryArg.chatId}`,
        method: "PATCH",
        body: queryArg.chatUpdate,
      }),
    }),
    sendMessage: build.mutation<SendMessageApiResponse, SendMessageApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/chats/${queryArg.chatId}/messages`,
        method: "POST",
        body: queryArg.messageIn,
      }),
    }),
    stopAnswer: build.mutation<StopAnswerApiResponse, StopAnswerApiArg>({
      query: (queryArg) => ({ url: `/api/v1/chats/${queryArg.chatId}/stop`, method: "POST" }),
    }),
    deleteDocument: build.mutation<DeleteDocumentApiResponse, DeleteDocumentApiArg>({
      query: (queryArg) => ({ url: `/api/v1/documents/${queryArg.documentId}`, method: "DELETE" }),
    }),
    getIndexReport: build.query<GetIndexReportApiResponse, GetIndexReportApiArg>({
      query: (queryArg) => ({ url: `/api/v1/documents/${queryArg.documentId}/index-report` }),
    }),
    listGroups: build.query<ListGroupsApiResponse, ListGroupsApiArg>({
      query: () => ({ url: `/api/v1/groups` }),
    }),
    createGroup: build.mutation<CreateGroupApiResponse, CreateGroupApiArg>({
      query: (queryArg) => ({ url: `/api/v1/groups`, method: "POST", body: queryArg.groupCreate }),
    }),
    deleteGroup: build.mutation<DeleteGroupApiResponse, DeleteGroupApiArg>({
      query: (queryArg) => ({ url: `/api/v1/groups/${queryArg.groupId}`, method: "DELETE" }),
    }),
    updateGroup: build.mutation<UpdateGroupApiResponse, UpdateGroupApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/groups/${queryArg.groupId}`,
        method: "PATCH",
        body: queryArg.groupUpdate,
      }),
    }),
    listChats: build.query<ListChatsApiResponse, ListChatsApiArg>({
      query: (queryArg) => ({ url: `/api/v1/groups/${queryArg.groupId}/chats` }),
    }),
    createChat: build.mutation<CreateChatApiResponse, CreateChatApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/groups/${queryArg.groupId}/chats`,
        method: "POST",
        body: queryArg.chatCreate,
      }),
    }),
    listDocuments: build.query<ListDocumentsApiResponse, ListDocumentsApiArg>({
      query: (queryArg) => ({ url: `/api/v1/groups/${queryArg.groupId}/documents` }),
    }),
    uploadDocument: build.mutation<UploadDocumentApiResponse, UploadDocumentApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/groups/${queryArg.groupId}/documents`,
        method: "POST",
        body: queryArg.bodyUploadDocument,
      }),
    }),
    getGroupEmbeddings: build.query<GetGroupEmbeddingsApiResponse, GetGroupEmbeddingsApiArg>({
      query: (queryArg) => ({ url: `/api/v1/groups/${queryArg.groupId}/embeddings` }),
    }),
    addGroupModel: build.mutation<AddGroupModelApiResponse, AddGroupModelApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/groups/${queryArg.groupId}/embeddings`,
        method: "POST",
        body: queryArg.groupModelIn,
      }),
    }),
    removeGroupModel: build.mutation<RemoveGroupModelApiResponse, RemoveGroupModelApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/groups/${queryArg.groupId}/embeddings/${queryArg.key}`,
        method: "DELETE",
      }),
    }),
    reindexGroup: build.mutation<ReindexGroupApiResponse, ReindexGroupApiArg>({
      query: (queryArg) => ({ url: `/api/v1/groups/${queryArg.groupId}/reindex`, method: "POST" }),
    }),
    health: build.query<HealthApiResponse, HealthApiArg>({
      query: () => ({ url: `/api/v1/health` }),
    }),
    livez: build.query<LivezApiResponse, LivezApiArg>({
      query: () => ({ url: `/api/v1/livez` }),
    }),
    me: build.query<MeApiResponse, MeApiArg>({
      query: () => ({ url: `/api/v1/me` }),
    }),
    listOrgs: build.query<ListOrgsApiResponse, ListOrgsApiArg>({
      query: () => ({ url: `/api/v1/orgs` }),
    }),
    checkAccess: build.query<CheckAccessApiResponse, CheckAccessApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/access-check/${queryArg.userId}`,
      }),
    }),
    listWorkspaceChats: build.query<ListWorkspaceChatsApiResponse, ListWorkspaceChatsApiArg>({
      query: (queryArg) => ({ url: `/api/v1/orgs/${queryArg.orgId}/chats` }),
    }),
    createWorkspaceChat: build.mutation<CreateWorkspaceChatApiResponse, CreateWorkspaceChatApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/chats`,
        method: "POST",
        body: queryArg.chatCreate,
      }),
    }),
    deleteDataSource: build.mutation<DeleteDataSourceApiResponse, DeleteDataSourceApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/data-source`,
        method: "DELETE",
      }),
    }),
    getDataSource: build.query<GetDataSourceApiResponse, GetDataSourceApiArg>({
      query: (queryArg) => ({ url: `/api/v1/orgs/${queryArg.orgId}/data-source` }),
    }),
    putDataSource: build.mutation<PutDataSourceApiResponse, PutDataSourceApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/data-source`,
        method: "PUT",
        body: queryArg.dataSourceIn,
      }),
    }),
    testDataSource: build.mutation<TestDataSourceApiResponse, TestDataSourceApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/data-source/test`,
        method: "POST",
      }),
    }),
    putDefaultAgent: build.mutation<PutDefaultAgentApiResponse, PutDefaultAgentApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/default-agent`,
        method: "PUT",
        body: queryArg.defaultAgentIn,
      }),
    }),
    listDepartments: build.query<ListDepartmentsApiResponse, ListDepartmentsApiArg>({
      query: (queryArg) => ({ url: `/api/v1/orgs/${queryArg.orgId}/departments` }),
    }),
    createDepartment: build.mutation<CreateDepartmentApiResponse, CreateDepartmentApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/departments`,
        method: "POST",
        body: queryArg.departmentIn,
      }),
    }),
    deleteDepartment: build.mutation<DeleteDepartmentApiResponse, DeleteDepartmentApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/departments/${queryArg.departmentId}`,
        method: "DELETE",
      }),
    }),
    updateDepartment: build.mutation<UpdateDepartmentApiResponse, UpdateDepartmentApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/departments/${queryArg.departmentId}`,
        method: "PATCH",
        body: queryArg.departmentUpdate,
      }),
    }),
    putEgressPolicy: build.mutation<PutEgressPolicyApiResponse, PutEgressPolicyApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/egress-policy`,
        method: "PUT",
        body: queryArg.egressPolicyIn,
      }),
    }),
    getEmbedding: build.query<GetEmbeddingApiResponse, GetEmbeddingApiArg>({
      query: (queryArg) => ({ url: `/api/v1/orgs/${queryArg.orgId}/embedding` }),
    }),
    putEmbedding: build.mutation<PutEmbeddingApiResponse, PutEmbeddingApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/embedding`,
        method: "PUT",
        body: queryArg.embeddingIn,
      }),
    }),
    deleteCollection: build.mutation<DeleteCollectionApiResponse, DeleteCollectionApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/embedding/collections/${queryArg.key}`,
        method: "DELETE",
      }),
    }),
    addModel: build.mutation<AddModelApiResponse, AddModelApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/embedding/models`,
        method: "POST",
        body: queryArg.modelIn,
      }),
    }),
    deleteModel: build.mutation<DeleteModelApiResponse, DeleteModelApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/embedding/models/${queryArg.modelId}`,
        method: "DELETE",
      }),
    }),
    listFolderAccess: build.query<ListFolderAccessApiResponse, ListFolderAccessApiArg>({
      query: (queryArg) => ({ url: `/api/v1/orgs/${queryArg.orgId}/folder-access` }),
    }),
    setFolderAccess: build.mutation<SetFolderAccessApiResponse, SetFolderAccessApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/folder-access/${queryArg.groupId}`,
        method: "PUT",
        body: queryArg.folderAccessIn,
      }),
    }),
    listMembers: build.query<ListMembersApiResponse, ListMembersApiArg>({
      query: (queryArg) => ({ url: `/api/v1/orgs/${queryArg.orgId}/members` }),
    }),
    addMember: build.mutation<AddMemberApiResponse, AddMemberApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/members`,
        method: "POST",
        body: queryArg.memberIn,
      }),
    }),
    removeMember: build.mutation<RemoveMemberApiResponse, RemoveMemberApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/members/${queryArg.memberId}`,
        method: "DELETE",
      }),
    }),
    payments: build.query<PaymentsApiResponse, PaymentsApiArg>({
      query: (queryArg) => ({ url: `/api/v1/orgs/${queryArg.orgId}/payments` }),
    }),
    getPlan: build.query<GetPlanApiResponse, GetPlanApiArg>({
      query: (queryArg) => ({ url: `/api/v1/orgs/${queryArg.orgId}/plan` }),
    }),
    reindex: build.mutation<ReindexApiResponse, ReindexApiArg>({
      query: (queryArg) => ({ url: `/api/v1/orgs/${queryArg.orgId}/reindex`, method: "POST" }),
    }),
    getSettings: build.query<GetSettingsApiResponse, GetSettingsApiArg>({
      query: (queryArg) => ({ url: `/api/v1/orgs/${queryArg.orgId}/settings` }),
    }),
    listRequests: build.query<ListRequestsApiResponse, ListRequestsApiArg>({
      query: (queryArg) => ({ url: `/api/v1/orgs/${queryArg.orgId}/subscription-requests` }),
    }),
    createRequest: build.mutation<CreateRequestApiResponse, CreateRequestApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/orgs/${queryArg.orgId}/subscription-requests`,
        method: "POST",
        body: queryArg.requestIn,
      }),
    }),
    getPricing: build.query<GetPricingApiResponse, GetPricingApiArg>({
      query: () => ({ url: `/api/v1/plans` }),
    }),
    getQuote: build.query<GetQuoteApiResponse, GetQuoteApiArg>({
      query: (queryArg) => ({
        url: `/api/v1/quote`,
        params: {
          seats: queryArg.seats,
          doc_packs: queryArg.docPacks,
        },
      }),
    }),
  }),
  overrideExisting: false,
});
export { injectedRtkApi as enhancedApi };
export type AuditApiResponse = /** status 200 Successful Response */ AuditOut[];
export type AuditApiArg = {
  tenantId?: string | null;
  limit?: number;
};
export type AdminListRequestsApiResponse = /** status 200 Successful Response */ RequestOut[];
export type AdminListRequestsApiArg = {
  status?: ("new" | "handled") | null;
};
export type AdminHandleRequestApiResponse = /** status 200 Successful Response */ RequestOut;
export type AdminHandleRequestApiArg = {
  requestId: string;
};
export type ListTenantsApiResponse = /** status 200 Successful Response */ TenantOut[];
export type ListTenantsApiArg = void;
export type CreateTenantApiResponse = /** status 201 Successful Response */ TenantOut;
export type CreateTenantApiArg = {
  tenantCreate: TenantCreate;
};
export type GetTenantApiResponse = /** status 200 Successful Response */ TenantOut;
export type GetTenantApiArg = {
  tenantId: string;
};
export type AddAdminApiResponse = /** status 201 Successful Response */ AdminOut;
export type AddAdminApiArg = {
  tenantId: string;
  adminIn: AdminIn;
};
export type RemoveAdminApiResponse = unknown;
export type RemoveAdminApiArg = {
  tenantId: string;
  userId: string;
};
export type OffboardApiResponse = /** status 202 Successful Response */ any;
export type OffboardApiArg = {
  tenantId: string;
};
export type ListPaymentsApiResponse = /** status 200 Successful Response */ AdminPaymentOut[];
export type ListPaymentsApiArg = {
  tenantId: string;
};
export type RecordPaymentApiResponse = /** status 201 Successful Response */ AdminPaymentOut;
export type RecordPaymentApiArg = {
  tenantId: string;
  paymentIn: PaymentIn;
};
export type SetPlanApiResponse = unknown;
export type SetPlanApiArg = {
  tenantId: string;
  planIn: PlanIn;
};
export type ResumeApiResponse = unknown;
export type ResumeApiArg = {
  tenantId: string;
};
export type SuspendApiResponse = unknown;
export type SuspendApiArg = {
  tenantId: string;
  body: ReasonIn | null;
};
export type ListAgentsApiResponse = /** status 200 Successful Response */ AgentOut[];
export type ListAgentsApiArg = void;
export type CreateAgentApiResponse = /** status 201 Successful Response */ AgentOut;
export type CreateAgentApiArg = {
  agentCreate: AgentCreateWrite;
};
export type DeleteAgentApiResponse = unknown;
export type DeleteAgentApiArg = {
  agentId: string;
};
export type UpdateAgentApiResponse = /** status 200 Successful Response */ AgentOut;
export type UpdateAgentApiArg = {
  agentId: string;
  agentUpdate: AgentUpdateWrite;
};
export type TestAgentApiResponse = /** status 200 Successful Response */ TestResult;
export type TestAgentApiArg = {
  agentId: string;
};
export type AuthConfigApiResponse = /** status 200 Successful Response */ {
  [key: string]: boolean;
};
export type AuthConfigApiArg = void;
export type RefreshApiResponse = /** status 200 Successful Response */ AuthSession;
export type RefreshApiArg = {
  refreshRequest: RefreshRequest;
};
export type SignInApiResponse = /** status 200 Successful Response */ AuthSession;
export type SignInApiArg = {
  credentials: Credentials;
};
export type SignOutApiResponse = unknown;
export type SignOutApiArg = void;
export type SignUpApiResponse = /** status 200 Successful Response */ AuthSession;
export type SignUpApiArg = {
  credentials: Credentials;
};
export type DeleteChatApiResponse = unknown;
export type DeleteChatApiArg = {
  chatId: string;
};
export type GetChatApiResponse = /** status 200 Successful Response */ ChatDetail;
export type GetChatApiArg = {
  chatId: string;
};
export type UpdateChatApiResponse = /** status 200 Successful Response */ ChatOut;
export type UpdateChatApiArg = {
  chatId: string;
  chatUpdate: ChatUpdate;
};
export type SendMessageApiResponse = /** status 200 Successful Response */ any;
export type SendMessageApiArg = {
  chatId: string;
  messageIn: MessageIn;
};
export type StopAnswerApiResponse = unknown;
export type StopAnswerApiArg = {
  chatId: string;
};
export type DeleteDocumentApiResponse = unknown;
export type DeleteDocumentApiArg = {
  documentId: string;
};
export type GetIndexReportApiResponse = /** status 200 Successful Response */ IndexReportOut;
export type GetIndexReportApiArg = {
  documentId: string;
};
export type ListGroupsApiResponse = /** status 200 Successful Response */ GroupOut[];
export type ListGroupsApiArg = void;
export type CreateGroupApiResponse = /** status 201 Successful Response */ GroupOut;
export type CreateGroupApiArg = {
  groupCreate: GroupCreate;
};
export type DeleteGroupApiResponse = unknown;
export type DeleteGroupApiArg = {
  groupId: string;
};
export type UpdateGroupApiResponse = /** status 200 Successful Response */ GroupOut;
export type UpdateGroupApiArg = {
  groupId: string;
  groupUpdate: GroupUpdate;
};
export type ListChatsApiResponse = /** status 200 Successful Response */ ChatOut[];
export type ListChatsApiArg = {
  groupId: string;
};
export type CreateChatApiResponse = /** status 201 Successful Response */ ChatOut;
export type CreateChatApiArg = {
  groupId: string;
  chatCreate: ChatCreate;
};
export type ListDocumentsApiResponse = /** status 200 Successful Response */ DocumentOut[];
export type ListDocumentsApiArg = {
  groupId: string;
};
export type UploadDocumentApiResponse = /** status 201 Successful Response */ DocumentOut;
export type UploadDocumentApiArg = {
  groupId: string;
  bodyUploadDocument: BodyUploadDocument;
};
export type GetGroupEmbeddingsApiResponse =
  /** status 200 Successful Response */ GroupEmbeddingsOut;
export type GetGroupEmbeddingsApiArg = {
  groupId: string;
};
export type AddGroupModelApiResponse = /** status 202 Successful Response */ {
  [key: string]: number;
};
export type AddGroupModelApiArg = {
  groupId: string;
  groupModelIn: GroupModelIn;
};
export type RemoveGroupModelApiResponse = unknown;
export type RemoveGroupModelApiArg = {
  groupId: string;
  key: string;
};
export type ReindexGroupApiResponse = /** status 202 Successful Response */ {
  [key: string]: number;
};
export type ReindexGroupApiArg = {
  groupId: string;
};
export type HealthApiResponse = /** status 200 Successful Response */ {
  [key: string]: any;
};
export type HealthApiArg = void;
export type LivezApiResponse = /** status 200 Successful Response */ {
  [key: string]: string;
};
export type LivezApiArg = void;
export type MeApiResponse = /** status 200 Successful Response */ MeOut;
export type MeApiArg = void;
export type ListOrgsApiResponse = /** status 200 Successful Response */ OrgOut[];
export type ListOrgsApiArg = void;
export type CheckAccessApiResponse = /** status 200 Successful Response */ CheckOut;
export type CheckAccessApiArg = {
  orgId: string;
  userId: string;
};
export type ListWorkspaceChatsApiResponse = /** status 200 Successful Response */ ChatOut[];
export type ListWorkspaceChatsApiArg = {
  orgId: string;
};
export type CreateWorkspaceChatApiResponse = /** status 201 Successful Response */ ChatOut;
export type CreateWorkspaceChatApiArg = {
  orgId: string;
  chatCreate: ChatCreate;
};
export type DeleteDataSourceApiResponse = unknown;
export type DeleteDataSourceApiArg = {
  orgId: string;
};
export type GetDataSourceApiResponse = /** status 200 Successful Response */ DataSourceOut | null;
export type GetDataSourceApiArg = {
  orgId: string;
};
export type PutDataSourceApiResponse = /** status 200 Successful Response */ DataSourceOut;
export type PutDataSourceApiArg = {
  orgId: string;
  dataSourceIn: DataSourceIn;
};
export type TestDataSourceApiResponse = /** status 200 Successful Response */ DataSourceOut;
export type TestDataSourceApiArg = {
  orgId: string;
};
export type PutDefaultAgentApiResponse = /** status 200 Successful Response */ TenantSettingsOut;
export type PutDefaultAgentApiArg = {
  orgId: string;
  defaultAgentIn: DefaultAgentIn;
};
export type ListDepartmentsApiResponse = /** status 200 Successful Response */ DepartmentOut[];
export type ListDepartmentsApiArg = {
  orgId: string;
};
export type CreateDepartmentApiResponse = /** status 201 Successful Response */ DepartmentOut;
export type CreateDepartmentApiArg = {
  orgId: string;
  departmentIn: DepartmentIn;
};
export type DeleteDepartmentApiResponse = unknown;
export type DeleteDepartmentApiArg = {
  orgId: string;
  departmentId: string;
};
export type UpdateDepartmentApiResponse = /** status 200 Successful Response */ DepartmentOut;
export type UpdateDepartmentApiArg = {
  orgId: string;
  departmentId: string;
  departmentUpdate: DepartmentUpdate;
};
export type PutEgressPolicyApiResponse = /** status 200 Successful Response */ TenantSettingsOut;
export type PutEgressPolicyApiArg = {
  orgId: string;
  egressPolicyIn: EgressPolicyIn;
};
export type GetEmbeddingApiResponse = /** status 200 Successful Response */ EmbeddingOut;
export type GetEmbeddingApiArg = {
  orgId: string;
};
export type PutEmbeddingApiResponse = unknown;
export type PutEmbeddingApiArg = {
  orgId: string;
  embeddingIn: EmbeddingIn;
};
export type DeleteCollectionApiResponse = unknown;
export type DeleteCollectionApiArg = {
  orgId: string;
  key: string;
};
export type AddModelApiResponse = /** status 201 Successful Response */ OptionOut;
export type AddModelApiArg = {
  orgId: string;
  modelIn: ModelIn;
};
export type DeleteModelApiResponse = unknown;
export type DeleteModelApiArg = {
  orgId: string;
  modelId: string;
};
export type ListFolderAccessApiResponse = /** status 200 Successful Response */ FoldersAccessOut;
export type ListFolderAccessApiArg = {
  orgId: string;
};
export type SetFolderAccessApiResponse = /** status 200 Successful Response */ FolderAccessOut;
export type SetFolderAccessApiArg = {
  orgId: string;
  groupId: string;
  folderAccessIn: FolderAccessIn;
};
export type ListMembersApiResponse = /** status 200 Successful Response */ MemberOut[];
export type ListMembersApiArg = {
  orgId: string;
};
export type AddMemberApiResponse = /** status 201 Successful Response */ MemberOut;
export type AddMemberApiArg = {
  orgId: string;
  memberIn: MemberIn;
};
export type RemoveMemberApiResponse = unknown;
export type RemoveMemberApiArg = {
  orgId: string;
  memberId: string;
};
export type PaymentsApiResponse = /** status 200 Successful Response */ PaymentOut[];
export type PaymentsApiArg = {
  orgId: string;
};
export type GetPlanApiResponse = /** status 200 Successful Response */ PlanOut;
export type GetPlanApiArg = {
  orgId: string;
};
export type ReindexApiResponse = /** status 202 Successful Response */ ReindexOut;
export type ReindexApiArg = {
  orgId: string;
};
export type GetSettingsApiResponse = /** status 200 Successful Response */ TenantSettingsOut;
export type GetSettingsApiArg = {
  orgId: string;
};
export type ListRequestsApiResponse = /** status 200 Successful Response */ RequestOut[];
export type ListRequestsApiArg = {
  orgId: string;
};
export type CreateRequestApiResponse = /** status 201 Successful Response */ RequestOut;
export type CreateRequestApiArg = {
  orgId: string;
  requestIn: RequestIn;
};
export type GetPricingApiResponse = /** status 200 Successful Response */ PricingOut;
export type GetPricingApiArg = void;
export type GetQuoteApiResponse = /** status 200 Successful Response */ QuoteOut;
export type GetQuoteApiArg = {
  seats: number;
  docPacks: number;
};
export type AuditOut = {
  action: string;
  actor_id: string;
  created_at: string;
  details: {
    [key: string]: any;
  };
  id: string;
  tenant_id: string | null;
};
export type ValidationError = {
  ctx?: object;
  input?: any;
  loc: (string | number)[];
  msg: string;
  type: string;
};
export type HttpValidationError = {
  detail?: ValidationError[];
};
export type RequestOut = {
  created_at: string;
  doc_packs: number;
  handled_at: string | null;
  handled_by: string | null;
  id: string;
  message: string | null;
  requested_by: string;
  seats: number;
  status: string;
  tenant_id: string;
};
export type OrgKind = "personal" | "company";
export type TenantOut = {
  admin_emails: string[];
  admin_ids: string[];
  data_source_kind: string | null;
  data_source_status: string | null;
  doc_packs: number | null;
  document_count: number;
  egress_policy: string;
  id: string;
  kind: OrgKind;
  member_count: number;
  name: string;
  plan_code: string;
  seats: number | null;
  status: string;
  subscription_status: string;
};
export type TenantCreate = {
  activate?: boolean;
  doc_packs: number;
  member_emails?: string[];
  name: string;
  owner_email: string;
  seats: number;
};
export type Role = "admin" | "member";
export type AdminOut = {
  email: string;
  role: Role;
  user_id: string;
};
export type AdminIn = {
  email: string;
};
export type AdminPaymentOut = {
  amount_cents: number;
  created_at: string;
  currency: string;
  id: string;
  method: string;
  note: string | null;
  paid_at: string;
  period_end: string;
  period_start: string;
  receipt_no: string;
  recorded_by: string;
  tenant_id: string;
};
export type PaymentIn = {
  amount_cents: number;
  doc_packs?: number | null;
  note?: string | null;
  period_end: string;
  period_start: string;
  receipt_no: string;
  seats?: number | null;
};
export type PlanIn = {
  doc_packs?: number | null;
  seats?: number | null;
  status?: ("active" | "incomplete" | "canceled") | null;
};
export type ReasonIn = {
  reason?: string | null;
};
export type AgentKind = "local" | "managed" | "byok" | "custom_endpoint" | "platform_gpu";
export type AgentOut = {
  base_url: string | null;
  egress_blocked?: boolean;
  id: string;
  is_default: boolean;
  is_platform: boolean;
  key_last4: string | null;
  kind: AgentKind;
  last_verified_at: string | null;
  model: string;
  org_id: string | null;
  provider: string;
};
export type AgentCreate = {
  base_url?: string | null;
  consent?: boolean;
  is_default?: boolean;
  kind: "byok" | "custom_endpoint";
  model: string;
  org_id?: string | null;
  provider?: string;
};
export type AgentCreateWrite = {
  api_key: string;
  base_url?: string | null;
  consent?: boolean;
  is_default?: boolean;
  kind: "byok" | "custom_endpoint";
  model: string;
  org_id?: string | null;
  provider?: string;
};
export type AgentUpdate = {
  is_default?: boolean | null;
};
export type AgentUpdateWrite = {
  api_key?: string | null;
  is_default?: boolean | null;
};
export type TestResult = {
  agent: AgentOut;
  detail: string;
  ok: boolean;
};
export type AuthenticatedUser = {
  email: string;
  id: string;
};
export type AuthSession = {
  access_token: string;
  expires_in: number;
  refresh_token: string;
  user: AuthenticatedUser;
};
export type RefreshRequest = {
  refresh_token: string;
};
export type Credentials = {
  email: string;
  password: string;
};
export type MessageOut = {
  content: string;
  created_at: string;
  error: string | null;
  id: string;
  role: "user" | "assistant";
  sources: {
    [key: string]: any;
  }[];
  status: "generating" | "done";
};
export type ChatDetail = {
  agent_id: string | null;
  created_at: string;
  group_id: string | null;
  id: string;
  messages: MessageOut[];
  title: string;
  updated_at: string;
};
export type ChatOut = {
  agent_id: string | null;
  created_at: string;
  group_id: string | null;
  id: string;
  title: string;
  updated_at: string;
};
export type ChatUpdate = {
  agent_id?: string | null;
  title?: string | null;
};
export type MessageIn = {
  agent_id?: string | null;
  message: string;
};
export type GradesOut = {
  complete: number;
  correct: number;
  grounded: number;
  questions: number;
};
export type ExampleOut = {
  answer: string;
  before: boolean;
  now: boolean;
  question: string;
};
export type FoundOut = {
  before: number;
  now: number;
  of: number;
};
export type RecipeOut = {
  context: boolean;
  kind: string;
  label: string;
  overlap: number;
  size: number;
};
export type TrialOut = {
  buried: number;
  chosen: boolean;
  cut: number;
  found: number;
  label: string;
  pieces: number;
  why: string;
};
export type IndexReportOut = {
  answers: {
    [key: string]: GradesOut;
  } | null;
  document_id: string;
  examples: ExampleOut[];
  found: FoundOut | null;
  model: string | null;
  note: string | null;
  pieces: number;
  reason: string;
  recipe: RecipeOut;
  rows_cut: number;
  seconds: number | null;
  status: "improved" | "kept" | "rule";
  testing: boolean;
  text_kept: number;
  trials: TrialOut[];
};
export type Visibility = "company" | "restricted" | "private";
export type GroupOut = {
  created_at: string;
  description: string;
  id: string;
  my_access: "read" | "write";
  name: string;
  org_id: string;
  visibility: Visibility;
};
export type GroupCreate = {
  description?: string;
  embedding_models?: string[] | null;
  name: string;
  org_id?: string | null;
  visibility?: Visibility | null;
};
export type GroupUpdate = {
  description?: string | null;
  name?: string | null;
};
export type ChatCreate = {
  agent_id?: string | null;
};
export type SplitOut = {
  label: string;
  pieces: number;
  status: "improved" | "kept" | "rule";
  step: string | null;
  testing: boolean;
};
export type DocumentStatus =
  "uploaded" | "processing" | "indexed" | "failed" | "deleting" | "deleted";
export type DocumentOut = {
  content_type: string;
  created_at: string;
  error: string | null;
  filename: string;
  group_id: string;
  id: string;
  size_bytes: number;
  split: SplitOut | null;
  status: DocumentStatus;
};
export type BodyUploadDocument = {
  file: string;
};
export type AvailableOut = {
  dimensions: number;
  key: string;
  model: string;
  source: "platform" | "company";
};
export type GroupModelOut = {
  error: string | null;
  indexed: number;
  key: string;
  model: string;
  status: "ready" | "building" | "failed";
  total: number;
};
export type GroupEmbeddingsOut = {
  available: AvailableOut[];
  can_chat: boolean;
  models: GroupModelOut[];
};
export type GroupModelIn = {
  key: string;
};
export type MeOut = {
  can_chat: boolean;
  can_write: boolean;
  default_org_id: string;
  email: string;
  id: string;
  is_operator: boolean;
  role: Role;
  workspace_id: string;
};
export type OrgOut = {
  can_write: boolean;
  id: string;
  is_workspace: boolean;
  name: string;
  plan_id: string;
  read_only: boolean;
  role: Role;
  subscription_status: string;
};
export type ReasonOut = {
  department_id: string | null;
  kind: string;
};
export type CheckedFolderOut = {
  group_id: string;
  level: "none" | "read" | "write";
  name: string;
  reasons: ReasonOut[];
};
export type CheckOut = {
  can_chat: boolean;
  folders: CheckedFolderOut[];
  role: Role;
};
export type DataSourceOut = {
  collection: string;
  embedding_dimensions: number;
  key_last4: string;
  kind: "platform_qdrant" | "qdrant";
  last_checked_at: string | null;
  last_error: string | null;
  status: "pending" | "healthy" | "unhealthy" | "disabled";
  url: string;
};
export type DataSourceIn = {
  api_key?: string | null;
  collection?: string | null;
  url: string;
};
export type TenantSettingsOut = {
  default_agent_id: string | null;
  egress_policy: "platform_only" | "any";
  status: string;
};
export type DefaultAgentIn = {
  agent_id: string | null;
};
export type DepartmentOut = {
  id: string;
  member_ids: string[];
  name: string;
};
export type DepartmentIn = {
  name: string;
};
export type DepartmentUpdate = {
  member_ids?: string[] | null;
  name?: string | null;
};
export type EgressPolicyIn = {
  policy: "platform_only" | "any";
};
export type CollectionOut = {
  key: string;
  points: number;
};
export type OptionOut = {
  dimensions: number;
  id?: string | null;
  key: string;
  key_last4?: string | null;
  model: string;
  provider?: string | null;
  source?: "platform" | "company";
};
export type EmbeddingOut = {
  collections: CollectionOut[];
  current: string;
  default: string;
  options: OptionOut[];
};
export type EmbeddingIn = {
  key: string;
};
export type ModelIn = {
  api_key?: string | null;
  base_url?: string | null;
  consent?: boolean;
  model: string;
  provider: "openai" | "google" | "custom" | "fake";
};
export type FolderAccessOut = {
  department_ids: string[];
  documents: number;
  group_id: string;
  name: string;
  user_ids: string[];
  visibility: "company" | "restricted";
};
export type PrivateTotalsOut = {
  documents: number;
  folders: number;
  size_bytes: number;
};
export type FoldersAccessOut = {
  folders: FolderAccessOut[];
  private: PrivateTotalsOut;
};
export type FolderAccessIn = {
  department_ids?: string[];
  user_ids?: string[];
  visibility: "company" | "restricted";
};
export type MemberOut = {
  email: string;
  role: Role;
  user_id: string;
};
export type MemberIn = {
  email: string;
  role?: ("member" | "admin") | null;
};
export type PaymentOut = {
  amount_cents: number;
  currency: string;
  id: string;
  method: string;
  paid_at: string;
  period_end: string;
  period_start: string;
  receipt_no: string;
};
export type PlanOut = {
  blocker: string | null;
  code: string;
  current_period_end: string | null;
  days_left: number | null;
  doc_packs: number | null;
  limits: {
    [key: string]: number | boolean | null;
  };
  monthly_total_cents: number;
  name: string;
  seats: number | null;
  status: string;
  used: {
    [key: string]: number;
  };
  writable: boolean;
};
export type ReindexOut = {
  queued: number;
};
export type RequestIn = {
  doc_packs: number;
  message?: string | null;
  seats: number;
};
export type PricingOut = {
  credits_per_seat_month: number;
  currency: string;
  doc_pack_size: number;
  features: {
    [key: string]: boolean;
  };
  max_doc_packs: number;
  max_seats: number;
  min_doc_packs: number;
  min_seats: number;
  price_per_doc_pack_cents: number;
  price_per_seat_cents: number;
  storage_mb_per_doc_pack: number;
};
export type QuoteOut = {
  currency: string;
  doc_packs: number;
  doc_packs_total_cents: number;
  limits: {
    [key: string]: number;
  };
  monthly_total_cents: number;
  seats: number;
  seats_total_cents: number;
};
export const {
  useAuditQuery,
  useAdminListRequestsQuery,
  useAdminHandleRequestMutation,
  useListTenantsQuery,
  useCreateTenantMutation,
  useGetTenantQuery,
  useAddAdminMutation,
  useRemoveAdminMutation,
  useOffboardMutation,
  useListPaymentsQuery,
  useRecordPaymentMutation,
  useSetPlanMutation,
  useResumeMutation,
  useSuspendMutation,
  useListAgentsQuery,
  useCreateAgentMutation,
  useDeleteAgentMutation,
  useUpdateAgentMutation,
  useTestAgentMutation,
  useAuthConfigQuery,
  useRefreshMutation,
  useSignInMutation,
  useSignOutMutation,
  useSignUpMutation,
  useDeleteChatMutation,
  useGetChatQuery,
  useUpdateChatMutation,
  useSendMessageMutation,
  useStopAnswerMutation,
  useDeleteDocumentMutation,
  useGetIndexReportQuery,
  useListGroupsQuery,
  useCreateGroupMutation,
  useDeleteGroupMutation,
  useUpdateGroupMutation,
  useListChatsQuery,
  useCreateChatMutation,
  useListDocumentsQuery,
  useUploadDocumentMutation,
  useGetGroupEmbeddingsQuery,
  useAddGroupModelMutation,
  useRemoveGroupModelMutation,
  useReindexGroupMutation,
  useHealthQuery,
  useLivezQuery,
  useMeQuery,
  useListOrgsQuery,
  useCheckAccessQuery,
  useListWorkspaceChatsQuery,
  useCreateWorkspaceChatMutation,
  useDeleteDataSourceMutation,
  useGetDataSourceQuery,
  usePutDataSourceMutation,
  useTestDataSourceMutation,
  usePutDefaultAgentMutation,
  useListDepartmentsQuery,
  useCreateDepartmentMutation,
  useDeleteDepartmentMutation,
  useUpdateDepartmentMutation,
  usePutEgressPolicyMutation,
  useGetEmbeddingQuery,
  usePutEmbeddingMutation,
  useDeleteCollectionMutation,
  useAddModelMutation,
  useDeleteModelMutation,
  useListFolderAccessQuery,
  useSetFolderAccessMutation,
  useListMembersQuery,
  useAddMemberMutation,
  useRemoveMemberMutation,
  usePaymentsQuery,
  useGetPlanQuery,
  useReindexMutation,
  useGetSettingsQuery,
  useListRequestsQuery,
  useCreateRequestMutation,
  useGetPricingQuery,
  useGetQuoteQuery,
} = injectedRtkApi;
