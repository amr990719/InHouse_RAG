import { enhancedApi as generated } from "./generated";
import type { DocumentOut } from "./generated";

export * from "./generated";
export { configureApiClient } from "./emptyApi";
export type { ApiClientConfig } from "./emptyApi";
export * from "./chat";
export * from "./providers";
export * from "./workspace";

/** Generated endpoints plus cache tags, so lists refresh after every change. */
const tagged = generated.enhanceEndpoints({
  addTagTypes: [
    "Agents",
    "Groups",
    "Documents",
    "Chats",
    "Orgs",
    "Members",
    "Embedding",
    "GroupModels",
    "Settings",
    "Access",
  ],
  endpoints: {
    listAgents: { providesTags: ["Agents"] },
    createAgent: { invalidatesTags: ["Agents"] },
    updateAgent: { invalidatesTags: ["Agents"] },
    deleteAgent: { invalidatesTags: ["Agents"] },
    testAgent: { invalidatesTags: ["Agents"] }, // a successful test updates last_verified_at
    listGroups: { providesTags: ["Groups"] },
    createGroup: { invalidatesTags: ["Groups", "GroupModels", "Access"] },
    updateGroup: { invalidatesTags: ["Groups"] },
    deleteGroup: { invalidatesTags: ["Groups", "Documents", "Chats", "Access"] },
    listDocuments: { providesTags: ["Documents"] },
    getGroupEmbeddings: { providesTags: ["GroupModels"] },
    addGroupModel: { invalidatesTags: ["GroupModels", "Embedding"] },
    removeGroupModel: { invalidatesTags: ["GroupModels", "Embedding"] },
    reindexGroup: { invalidatesTags: ["Documents", "GroupModels"] },
    listChats: { providesTags: ["Chats"] },
    createChat: { invalidatesTags: ["Chats"] },
    updateChat: { invalidatesTags: ["Chats"] },
    deleteChat: { invalidatesTags: ["Chats"] },
    listWorkspaceChats: { providesTags: ["Chats"] },
    createWorkspaceChat: { invalidatesTags: ["Chats"] },
    deleteDocument: { invalidatesTags: ["Documents", "GroupModels", "Access"] },
    listDepartments: { providesTags: ["Access"] },
    createDepartment: { invalidatesTags: ["Access"] },
    updateDepartment: { invalidatesTags: ["Access"] },
    deleteDepartment: { invalidatesTags: ["Access"] },
    listFolderAccess: { providesTags: ["Access"] },
    setFolderAccess: { invalidatesTags: ["Access", "Groups"] },
    checkAccess: { providesTags: ["Access"] },
    listOrgs: { providesTags: ["Orgs"] },
    listMembers: { providesTags: ["Members"] },
    getEmbedding: { providesTags: ["Embedding"] },
    putEmbedding: { invalidatesTags: ["Embedding", "Documents"] },
    deleteCollection: { invalidatesTags: ["Embedding"] },
    reindex: { invalidatesTags: ["Embedding", "Documents"] },
    addModel: { invalidatesTags: ["Embedding", "GroupModels"] },
    deleteModel: { invalidatesTags: ["Embedding", "GroupModels"] },
    addMember: { invalidatesTags: ["Members", "Access"] },
    putEgressPolicy: { invalidatesTags: ["Agents", "Settings"] },
    getSettings: { providesTags: ["Settings"] },
    removeMember: { invalidatesTags: ["Members", "Access"] },
  },
});

/**
 * File upload. The generated endpoint types the body as JSON, so this one is written by hand.
 * `form` must contain a `file` field (browser File, or React Native `{ uri, name, type }`).
 */
// overrideExisting: dev hot reload re-runs this module against an already-injected api.
export const api = tagged.injectEndpoints({
  overrideExisting: true,
  endpoints: (build) => ({
    uploadFile: build.mutation<DocumentOut, { groupId: string; form: FormData }>({
      query: ({ groupId, form }) => ({
        url: `/api/v1/groups/${groupId}/documents`,
        method: "POST",
        body: form,
      }),
      invalidatesTags: ["Documents", "GroupModels", "Access"],
    }),
  }),
});

export const { useUploadFileMutation } = api;

/** Pulls the backend's `detail` message out of an RTK Query error. */
export function errorMessage(error: unknown): string {
  if ((error as { status?: unknown } | undefined)?.status === "FETCH_ERROR") {
    return "Could not reach the server. Check your connection and try again.";
  }
  const data = (error as { data?: { detail?: unknown } } | undefined)?.data;
  if (typeof data?.detail === "string") return data.detail;
  if (Array.isArray(data?.detail)) return "Please check the form fields.";
  return "Something went wrong. Please try again.";
}
