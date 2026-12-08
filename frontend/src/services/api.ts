import axios from 'axios';
import type { AxiosInstance, InternalAxiosRequestConfig } from 'axios';
import type {
  LoginResponse,
  Student,
  Supervisor,
  CommitteeMember,
  ProjectCategory,
  Group,
  ProjectGroup,
  GroupJoinRequestInfo,
  Project,
  SupervisorOfStudentGroup,
  Document,
  DocumentComment,
  DocumentRequirement,
  DocumentTypeValue,
  ChatMessage,
  Notification,
  NotificationPreference,
  NotificationUnreadCount,
  PaginatedResponse,
  SupervisorAnalytics,
  CommitteeMemberAnalytics,
  AuditLog,
  AuditLogStats,
  // External Examiner Types
  ExternalExaminer,
  ExternalExaminerListItem,
  ExternalDashboardData,
  ExternalGroup,
  ExternalGroupDetail,
  ExternalGroupCreate,
  ExternalGroupAssignment,
  ExternalEvaluation,
  ExternalEvaluationCreate,
  EvaluationSchedule,
  EvaluationScheduleCreate,
  ThesisDeferralRequest,
} from '../types';

import i18next from 'i18next';
import { triggerGlobalToast } from '../contexts/ToastContext';

const resolveApiBaseUrl = (): string => {
  let url = (import.meta.env.VITE_API_BASE_URL || '/app').trim();
  if (url.includes('smart-fyp-backend.onrender.com')) {
    url = url.replace('smart-fyp-backend.onrender.com', 'smart-fyp-management.onrender.com');
  }
  if (url.includes('smart-fyp-main-backend.onrender.com')) {
    url = url.replace('smart-fyp-main-backend.onrender.com', 'smart-fyp-management.onrender.com');
  }
  return url;
};

export const normalizeMediaUrl = (fileUrl: string): string => {
  if (!fileUrl) return '';
  const trimmed = fileUrl.trim();
  const rootUrl = (API_BASE_URL || '/app').replace(/\/app\/?$/, '').replace(/\/api\/?$/, '');
  if (!trimmed.startsWith('http://') && !trimmed.startsWith('https://')) {
    if (rootUrl && trimmed.startsWith('/')) {
      return `${rootUrl}${trimmed}`;
    }
    return trimmed;
  }
  if (typeof window !== 'undefined' && window.location.hostname !== 'localhost' && window.location.hostname !== '127.0.0.1') {
    if (trimmed.includes('localhost:8000') || trimmed.includes('127.0.0.1:8000')) {
      const path = trimmed.replace(/^https?:\/\/[^/]+/, '');
      return rootUrl ? `${rootUrl}${path}` : path;
    }
  }
  return trimmed;
};

export const API_BASE_URL = resolveApiBaseUrl();


class ApiService {
  private api: AxiosInstance;
  private pendingRequests = new Map<string, Promise<any>>();
  private isRefreshing = false;
  private failedQueue: Array<{
    resolve: (token: string) => void;
    reject: (error: any) => void;
  }> = [];

  /**
   * Axios instance đã gắn token và tự refresh khi gặp 401.
   * Component cần gọi endpoint chưa có wrapper thì dùng `apiClient`, không import `axios` trực tiếp.
   */
  get client(): AxiosInstance {
    return this.api;
  }

  private processQueue(error: any, token: string | null = null) {
    this.failedQueue.forEach((prom) => {
      if (error) {
        prom.reject(error);
      } else if (token) {
        prom.resolve(token);
      }
    });
    this.failedQueue = [];
  }

  private deduplicateRequest<T>(key: string, fetcher: () => Promise<T>, ttlMs = 2500): Promise<T> {
    if (this.pendingRequests.has(key)) {
      return this.pendingRequests.get(key) as Promise<T>;
    }
    const promise = fetcher().finally(() => {
      setTimeout(() => {
        this.pendingRequests.delete(key);
      }, ttlMs);
    });
    this.pendingRequests.set(key, promise);
    return promise;
  }

  constructor() {
    this.api = axios.create({
      baseURL: API_BASE_URL,
      withCredentials: true,
      headers: {
        'Content-Type': 'application/json',
      },
    });

    // Request interceptor to add auth token
    this.api.interceptors.request.use(
      (config: InternalAxiosRequestConfig) => {
        const token = localStorage.getItem('access_token');
        if (token && config.headers) {
          config.headers.Authorization = `Bearer ${token}`;
        }
        return config;
      },
      (error) => Promise.reject(error)
    );

    // Response interceptor to handle token refresh via HttpOnly Cookie and network errors
    this.api.interceptors.response.use(
      (response) => response,
      async (error) => {
        // Check for network connectivity failure
        if (!navigator.onLine || error.code === 'ERR_NETWORK' || error.message?.includes('Network Error')) {
          const fallback = 'Mất kết nối Internet, vui lòng kiểm tra đường truyền';
          triggerGlobalToast(
            i18next.isInitialized ? i18next.t('errors.networkOffline', fallback) : fallback,
            'warning',
            6000
          );
        }

        const originalRequest = error.config;
        if (!originalRequest) return Promise.reject(error);

        const isAuthEndpoint = originalRequest.url?.includes('/login/') ||
          originalRequest.url?.includes('/token/refresh/') ||
          originalRequest.url?.includes('/token/logout/');

        if (error.response?.status === 401 && !originalRequest._retry && !isAuthEndpoint) {
          if (this.isRefreshing) {
            return new Promise<string>((resolve, reject) => {
              this.failedQueue.push({ resolve, reject });
            })
              .then((newToken) => {
                originalRequest._retry = true;
                if (originalRequest.headers) {
                  originalRequest.headers.Authorization = `Bearer ${newToken}`;
                }
                return this.api(originalRequest);
              })
              .catch((err) => Promise.reject(err));
          }

          originalRequest._retry = true;
          this.isRefreshing = true;

          try {
            // Send request to refresh token endpoint - HttpOnly cookie attached automatically via withCredentials
            const response = await axios.post(`${API_BASE_URL}/token/refresh/`, {}, { withCredentials: true });
            const { access } = response.data;
            localStorage.setItem('access_token', access);
            this.processQueue(null, access);
            if (originalRequest.headers) {
              originalRequest.headers.Authorization = `Bearer ${access}`;
            }
            return this.api(originalRequest);
          } catch (refreshError) {
            this.processQueue(refreshError, null);
            localStorage.removeItem('access_token');
            localStorage.removeItem('refresh_token');
            localStorage.removeItem('user_type');
            if (typeof window !== 'undefined' && window.location.pathname !== '/login') {
              sessionStorage.setItem('session_expired', '1');
              window.dispatchEvent(new CustomEvent('auth:session-expired'));
            }
            return Promise.reject(refreshError);
          } finally {
            this.isRefreshing = false;
          }
        }
        return Promise.reject(error);
      }
    );
  }

  // Auth
  async studentLogin(registrationNo: string, password: string): Promise<LoginResponse> {
    const response = await this.api.post<LoginResponse>('/student/login/', {
      registration_no: registrationNo,
      password,
    });
    return response.data;
  }

  async supervisorLogin(email: string, password: string): Promise<LoginResponse> {
    const response = await this.api.post<LoginResponse>('/supervisor/login/', {
      email,
      password,
    });
    return response.data;
  }

  async committeeMemberLogin(email: string, password: string): Promise<LoginResponse> {
    const response = await this.api.post<LoginResponse>('/committee_member/login/', {
      email,
      password,
    });
    return response.data;
  }

  async googleSsoLogin(credential?: string, email?: string): Promise<{ access: string; user_type: string; user: any; message?: string }> {
    const response = await this.api.post<{ access: string; user_type: string; user: any; message?: string }>('/auth/google/', {
      credential,
      email,
    });
    return response.data;
  }

  async changePassword(oldPassword: string, newPassword: string): Promise<void> {
    await this.api.post('/change_password/', {
      old_password: oldPassword,
      new_password: newPassword,
    });
  }

  // Student Profile
  async getStudentProfile(): Promise<Student> {
    return this.deduplicateRequest('student-profile', async () => {
      const response = await this.api.get<Student>('/student/profile/');
      return response.data;
    });
  }

  // Tiến trình đợt đồ án (6 giai đoạn) — dùng cho thanh tiến trình trên đầu trang
  async getBatchProgress(batchId?: number | null): Promise<any> {
    const response = await this.api.get('/batches/progress/', {
      params: batchId ? { batch_id: batchId } : undefined,
    });
    return response.data;
  }

  // WebSocket Ticket
  async getWebSocketTicket(groupId: number): Promise<{ ticket: string; expires_in: number }> {
    const response = await this.api.post<{ ticket: string; expires_in: number }>('/ws-ticket/', { group_id: groupId });
    return response.data;
  }

  // Supervisor Profile
  async getSupervisorProfile(): Promise<Supervisor> {
    return this.deduplicateRequest('supervisor-profile', async () => {
      const response = await this.api.get<Supervisor>('/supervisor/profile/');
      return response.data;
    });
  }

  async updateSupervisorProfile(data: Partial<Supervisor>): Promise<Supervisor> {
    this.pendingRequests.delete('supervisor-profile');
    const response = await this.api.patch<Supervisor>('/supervisor/profile/', data);
    return response.data;
  }

  // Committee Member Profile
  async getCommitteeMemberProfile(): Promise<CommitteeMember> {
    return this.deduplicateRequest('committee-profile', async () => {
      const response = await this.api.get<CommitteeMember>('/committee_member/profile/');
      return response.data;
    });
  }

  // Committee Member Groups (for evaluation)
  async getCommitteeMemberGroups(params?: { batch_id?: number; council_id?: number }): Promise<{ results: SupervisorOfStudentGroup[]; count: number }> {
    const response = await this.api.get<{ results: SupervisorOfStudentGroup[]; count: number } | SupervisorOfStudentGroup[]>('/committee-member/groups/', { params });
    // Handle paginated response
    if (Array.isArray(response.data)) {
      return { results: response.data, count: response.data.length };
    }
    return response.data;
  }

  // My Defense Councils (multi-batch / multi-council selector)
  async getMyCouncils(): Promise<Array<{
    council_id: number;
    council_number: number;
    council_name: string;
    batch_id: number | null;
    batch_code: string | null;
    batch_name: string | null;
    role: string;
    role_display: string;
    session_date: string | null;
    session_time: string | null;
    defense_room: string | null;
    is_finalized: boolean;
    is_scores_locked: boolean;
    student_count: number;
  }>> {
    const response = await this.api.get('/council/my-councils/');
    return Array.isArray(response.data) ? response.data : [];
  }

  // Students List
  async getStudentsList(options?: { forRequest?: boolean; search?: string }): Promise<{ results: Student[]; count: number }> {
    const params: Record<string, string> = {};
    if (options?.forRequest) params.for_request = 'true';
    if (options?.search) params.search = options.search;
    const response = await this.api.get<{ results: Student[]; count: number }>('/listofstudents/', { params });
    return response.data;
  }

  // Project Categories
  async getProjectCategories(): Promise<ProjectCategory[]> {
    return this.deduplicateRequest('project-categories', async () => {
      const response = await this.api.get<ProjectCategory[] | { results: ProjectCategory[] }>('/project/categories/');
      if (Array.isArray(response.data)) {
        return response.data;
      } else if (response.data && (response.data as any).results) {
        return (response.data as any).results;
      }
      return [];
    }, 10000);
  }

  // Groups
  async getGroupRequests(options?: { requested?: 'to' | 'from'; status?: string; search?: string }): Promise<Group[]> {
    const params: Record<string, string> = {};
    if (options?.requested) params.requested = options.requested;
    if (options?.status) params.status = options.status;
    if (options?.search) params.search = options.search;
    const response = await this.api.get<Group[] | { results: Group[] }>('/groupmate/request/', { params });
    // Handle paginated response
    if (Array.isArray(response.data)) {
      return response.data;
    } else if (response.data.results) {
      return response.data.results;
    }
    return [];
  }

  async getGroupRequest(id: number): Promise<Group> {
    const response = await this.api.get<Group>(`/groupmate/request/${id}/`);
    return response.data;
  }

  async createGroupRequest(data: { student_2: number; project_category: number }): Promise<Group> {
    const response = await this.api.post<Group>('/groupmate/request/', data);
    return response.data;
  }

  async updateGroupRequest(id: number, data: Partial<Group>): Promise<Group> {
    const response = await this.api.patch<Group>(`/groupmate/request/?pk=${id}`, data);
    return response.data;
  }

  async getGroup(id: number): Promise<Group> {
    const response = await this.api.get<Group>(`/group/${id}/`);
    return response.data;
  }

  async getGroupComments(groupId: number): Promise<any[]> {
    const response = await this.api.get(`/groupmate/${groupId}/comments/`);
    return response.data;
  }

  async createGroupComment(groupId: number, comment: string): Promise<any> {
    const response = await this.api.post(`/groupmate/${groupId}/comments/`, { comment });
    return response.data;
  }

  // ==========================================
  // Student Capstone Group Management (15 Features)
  // ==========================================

  async getRecruitingGroups(search?: string): Promise<ProjectGroup[]> {
    const params = search ? { search } : {};
    const response = await this.api.get<ProjectGroup[]>('/student-groups/recruiting/', { params });
    return response.data;
  }

  async createStudentGroup(data: {
    name: string;
    tentative_topic?: string;
    tentative_description?: string;
    max_members?: number;
  }): Promise<{ message: string; group: ProjectGroup }> {
    const response = await this.api.post<{ message: string; group: ProjectGroup }>('/student-groups/create/', data);
    return response.data;
  }

  async getMyStudentGroup(): Promise<{ has_group: boolean; group?: ProjectGroup; message?: string }> {
    const response = await this.api.get<{ has_group: boolean; group?: ProjectGroup; message?: string }>('/student-groups/my-group/');
    return response.data;
  }

  async requestToJoinGroup(groupId: number, message?: string): Promise<{ message: string; request: GroupJoinRequestInfo }> {
    const response = await this.api.post<{ message: string; request: GroupJoinRequestInfo }>(
      `/student-groups/${groupId}/join-request/`,
      { message }
    );
    return response.data;
  }

  async getMySentJoinRequests(): Promise<GroupJoinRequestInfo[]> {
    const response = await this.api.get<GroupJoinRequestInfo[]>('/student-groups/my-join-requests/');
    return response.data;
  }

  async approveJoinRequest(requestId: number): Promise<{ message: string; group: ProjectGroup }> {
    const response = await this.api.post<{ message: string; group: ProjectGroup }>(
      `/student-groups/join-requests/${requestId}/approve/`
    );
    return response.data;
  }

  async rejectJoinRequest(requestId: number): Promise<{ message: string }> {
    const response = await this.api.post<{ message: string }>(
      `/student-groups/join-requests/${requestId}/reject/`
    );
    return response.data;
  }

  async kickGroupMember(memberId: number): Promise<{ message: string; group: ProjectGroup }> {
    const response = await this.api.post<{ message: string; group: ProjectGroup }>(
      '/student-groups/kick-member/',
      { member_id: memberId }
    );
    return response.data;
  }

  async leaveGroup(): Promise<{ message: string }> {
    const response = await this.api.post<{ message: string }>('/student-groups/leave/');
    return response.data;
  }

  async disbandGroup(): Promise<{ message: string }> {
    const response = await this.api.post<{ message: string }>('/student-groups/disband/');
    return response.data;
  }

  async transferLeadership(newLeaderId: number): Promise<{ message: string; group: ProjectGroup }> {
    const response = await this.api.post<{ message: string; group: ProjectGroup }>(
      '/student-groups/transfer-leadership/',
      { new_leader_id: newLeaderId }
    );
    return response.data;
  }

  async updateTopicProposal(data: {
    topic_title: string;
    topic_description?: string;
  }): Promise<{ message: string; group: ProjectGroup }> {
    const response = await this.api.post<{ message: string; group: ProjectGroup }>(
      '/student-groups/update-topic/',
      data
    );
    return response.data;
  }

  async reviewGroupTopic(
    groupId: number,
    data: { verdict: 'APPROVED' | 'REVISION_REQUESTED' | 'REJECTED'; notes?: string }
  ): Promise<{ message: string; group: ProjectGroup }> {
    const response = await this.api.post<{ message: string; group: ProjectGroup }>(
      `/student-groups/${groupId}/topic-review/`,
      data
    );
    return response.data;
  }

  async renameStudentGroup(name: string): Promise<{ message: string; group: ProjectGroup }> {
    const response = await this.api.post<{ message: string; group: ProjectGroup }>(
      '/student-groups/rename/',
      { name }
    );
    return response.data;
  }

  async broadcastAnnouncement(data: { title: string; message: string }): Promise<{ message: string; recipient_count: number }> {
    const response = await this.api.post<{ message: string; recipient_count: number }>(
      '/supervisor/broadcast-announcement/',
      data
    );
    return response.data;
  }

  async getStudentSupervisionLogs(): Promise<any[]> {
    const response = await this.api.get<any[]>('/student/supervision-logs/');
    return response.data;
  }


  // Projects
  async getProjects(options?: {
    categoryId?: number;
    supervisorId?: number;
    search?: string;
    /** Admin-set, category-wise projects (offered to students) */
    offered?: boolean;
    mineOnly?: boolean;
  }): Promise<Project[]> {
    const params: Record<string, string | number | boolean> = {};
    if (options?.categoryId) params.category_id = options.categoryId;
    if (options?.supervisorId) params.supervisor_id = options.supervisorId;
    if (options?.search) params.search = options.search;
    if (options?.offered === true) params.offered = true;
    if (options?.mineOnly === true) params.mine_only = true;
    const response = await this.api.get<Project[] | { results: Project[] }>('/projects/list/', { params });
    // Handle paginated response
    if (Array.isArray(response.data)) {
      return response.data;
    } else if (response.data.results) {
      return response.data.results;
    }
    return [];
  }

  async createProject(data: Partial<Project>): Promise<Project> {
    const response = await this.api.post<Project>('/projects/list/', data);
    return response.data;
  }

  async getProject(id: number): Promise<Project> {
    const response = await this.api.get<Project>(`/project/${id}/`);
    return response.data;
  }

  async updateProject(id: number, data: Partial<Project>): Promise<Project> {
    const response = await this.api.patch<Project>(`/project/${id}/`, data);
    return response.data;
  }

  async deleteProject(id: number): Promise<void> {
    await this.api.delete(`/project/${id}/`);
  }

  // Supervisors
  async getSupervisors(options?: { categoryId?: number; search?: string }): Promise<{ results: Supervisor[] }> {
    const params: Record<string, string | number> = {};
    if (options?.categoryId) params.category = options.categoryId;
    if (options?.search) params.search = options.search;
    const response = await this.api.get<{ results: Supervisor[] }>('/supervisor/list/', { params });
    return response.data;
  }

  // Supervisor Requests
  async getSupervisorRequests(requested?: 'to' | 'from'): Promise<{ results: SupervisorOfStudentGroup[] }> {
    const params = requested ? { requested } : {};
    const response = await this.api.get<{ results: SupervisorOfStudentGroup[] }>('/supervisor/student/request/', { params });
    return response.data;
  }

  async getSupervisorRequest(id: number): Promise<SupervisorOfStudentGroup> {
    const response = await this.api.get<SupervisorOfStudentGroup>(`/supervisor-student/${id}/`);
    return response.data;
  }

  async createSupervisorRequest(data: { supervisor: number; project: number | Partial<Project> }): Promise<SupervisorOfStudentGroup> {
    const response = await this.api.post<SupervisorOfStudentGroup>('/supervisor/student/request/', data);
    return response.data;
  }

  async updateSupervisorRequest(id: number, data: Partial<SupervisorOfStudentGroup>): Promise<SupervisorOfStudentGroup> {
    const response = await this.api.patch<SupervisorOfStudentGroup>(`/supervisor/student/request/?pk=${id}`, data);
    return response.data;
  }

  async respondToSupervisorRequest(supervisorStudentId: number, status: 'accepted' | 'rejected'): Promise<SupervisorOfStudentGroup> {
    const response = await this.api.post<SupervisorOfStudentGroup>('/supervisor/student/response/', {
      supervisor_student_id: supervisorStudentId,
      status,
    });
    return response.data;
  }

  // Comments
  async getSupervisorStudentComments(groupId?: number, page?: number): Promise<{ results: any[]; count: number; next: string | null; previous: string | null }> {
    const params: any = {};
    if (groupId) params.group = groupId;
    if (page) params.page = page;
    const response = await this.api.get<{ results: any[]; count: number; next: string | null; previous: string | null } | any[]>('/supervisor/student/comments/', { params });
    // Handle paginated response
    if (response.data && typeof response.data === 'object' && 'results' in response.data) {
      return response.data as { results: any[]; count: number; next: string | null; previous: string | null };
    }
    // Legacy non-paginated response
    const comments = Array.isArray(response.data) ? response.data : [];
    return { results: comments, count: comments.length, next: null, previous: null };
  }

  async createSupervisorStudentComment(data: { group: number; comment: string }): Promise<any> {
    const response = await this.api.post('/supervisor/student/comments/', data);
    return response.data;
  }

  // Documents
  async getDocuments(documentType: string, groupId?: number): Promise<Document[]> {
    const params = groupId ? { group: groupId } : {};
    const response = await this.api.get<{ count?: number; results?: Document[] } | Document[]>(`/proposal-document/${documentType}/`, { params });
    // Handle both paginated and non-paginated responses
    if (response.data && typeof response.data === 'object' && 'results' in response.data) {
      return response.data.results || [];
    }
    return Array.isArray(response.data) ? response.data : [];
  }

  async uploadDocument(
    documentType: string,
    data: FormData,
    onProgress?: (progressEvent: any) => void,
    signal?: AbortSignal
  ): Promise<Document> {
    const response = await this.api.post<Document>(`/proposal-document/${documentType}/`, data, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
      timeout: 120000, // 2 minutes timeout for large 20MB files
      onUploadProgress: onProgress,
      signal: signal,
    });
    return response.data;
  }

  async updateDocumentStatus(documentType: string, documentId: number, status: string): Promise<Document> {
    const response = await this.api.patch<Document>(`/proposal-document/${documentType}/?pk=${documentId}`, { status });
    return response.data;
  }

  /** Submit an accepted document to committee (before deadline). Committee sees only submitted documents. */
  async submitDocumentToCommittee(documentType: string, documentId: number): Promise<Document> {
    const response = await this.api.post<Document>(`/document-submit-to-committee/${documentType}/${documentId}/`);
    return response.data;
  }

  async downloadDocument(fileUrl: string, fileName: string): Promise<void> {
    return this.downloadFile(fileUrl, fileName);
  }

  async fetchDocumentBlob(fileUrl: string): Promise<Blob> {
    let targetUrl = normalizeMediaUrl(fileUrl);
    if (targetUrl.includes('?')) {
      targetUrl += '&preview=1';
    } else {
      targetUrl += '?preview=1';
    }
    const requestConfig: { responseType: 'blob'; baseURL?: string } = { responseType: 'blob' };
    if (targetUrl.startsWith('/')) {
      requestConfig.baseURL = '';
    }
    const response = await this.api.get(targetUrl, requestConfig);
    return response.data;
  }

  async deleteDocument(documentType: string, documentId: number): Promise<void> {
    await this.api.delete(`/proposal-document/${documentType}/${documentId}/`);
  }

  /** Get a short-lived Signed URL for downloading or opening a file in browser */
  async getSignedMediaUrl(filePath: string): Promise<string> {
    try {
      const response = await this.api.get<{ signed_url: string }>(`/media/get-signed-url/`, {
        params: { file_path: filePath.replace(/^\//, '') },
      });
      const signedUrl = response.data.signed_url;
      return normalizeMediaUrl(signedUrl);
    } catch (error) {
      console.error('Failed to get signed media URL:', error);
      return filePath;
    }
  }

  // Document requirements (committee-defined deadlines; students see and submit against these)
  async getDocumentRequirements(semester?: string): Promise<DocumentRequirement[]> {
    const params: Record<string, string | number> = { page_size: 200 };
    if (semester) params.semester = semester;
    const response = await this.api.get<DocumentRequirement[] | { results: DocumentRequirement[] }>(
      '/document-requirements/',
      { params }
    );
    if (Array.isArray(response.data)) return response.data;
    if (response.data && 'results' in response.data) return response.data.results;
    return [];
  }

  async createDocumentRequirement(data: {
    document_type: DocumentTypeValue;
    title: string;
    deadline: string;
    allow_late_submission?: boolean;
    semester?: string | null;
  }): Promise<DocumentRequirement> {
    const response = await this.api.post<DocumentRequirement>('/document-requirements/', data);
    return response.data;
  }

  async getDocumentRequirement(id: number): Promise<DocumentRequirement> {
    const response = await this.api.get<DocumentRequirement>(`/document-requirements/${id}/`);
    return response.data;
  }

  async updateDocumentRequirement(
    id: number,
    data: Partial<Pick<DocumentRequirement, 'title' | 'deadline' | 'semester' | 'allow_late_submission'>>
  ): Promise<DocumentRequirement> {
    const response = await this.api.patch<DocumentRequirement>(`/document-requirements/${id}/`, data);
    return response.data;
  }

  async deleteDocumentRequirement(id: number): Promise<void> {
    await this.api.delete(`/document-requirements/${id}/`);
  }

  // Supervisor Documents
  async getSupervisorDocuments(params?: {
    document_type?: string;
    status?: string;
    group?: number;
  }): Promise<{ results: Document[]; count: number; next: string | null; previous: string | null }> {
    const response = await this.api.get<{ results: Document[]; count: number; next: string | null; previous: string | null } | Document[]>('/supervisor/documents/', { params });
    // Handle paginated response
    if (response.data && typeof response.data === 'object' && 'results' in response.data) {
      return response.data as { results: Document[]; count: number; next: string | null; previous: string | null };
    }
    // Legacy non-paginated response
    const docs = Array.isArray(response.data) ? response.data : [];
    return { results: docs, count: docs.length, next: null, previous: null };
  }

  async bulkDownloadSupervisorDocuments(groupIds: number[]): Promise<Blob> {
    const response = await this.api.post('/supervisor/documents/bulk-download/', { group_ids: groupIds }, {
      responseType: 'blob',
    });
    return response.data;
  }

  async getDocumentComments(documentId: number): Promise<DocumentComment[]> {
    const response = await this.api.get<DocumentComment[]>(`/documents/${documentId}/comments/`);
    return response.data;
  }

  async addDocumentComment(documentId: number, data: { section?: string; comment: string }): Promise<DocumentComment> {
    const response = await this.api.post<DocumentComment>(`/documents/${documentId}/comments/`, data);
    return response.data;
  }

  // Evaluations
  async getScopeDocumentEvaluation(groupId: number): Promise<any> {
    const response = await this.api.get(`/scope_document_evaluation_criteria/${groupId}/`);
    return response.data;
  }

  async updateScopeDocumentEvaluation(groupId: number, data: any): Promise<any> {
    const response = await this.api.patch(`/scope_document_evaluation_criteria/${groupId}/`, data);
    return response.data;
  }

  async getSRSEvaluationSupervisor(groupId: number): Promise<any> {
    const response = await this.api.get(`/srs-evaluation-supervisor/${groupId}/`);
    return response.data;
  }

  async updateSRSEvaluationSupervisor(groupId: number, data: any): Promise<any> {
    const response = await this.api.patch(`/srs-evaluation-supervisor/${groupId}/`, data);
    return response.data;
  }

  async getSRSEvaluationCommitteeMember(groupId: number): Promise<any> {
    const response = await this.api.get(`/srs-evaluation-committee-member/${groupId}/`);
    return response.data;
  }

  async updateSRSEvaluationCommitteeMember(groupId: number, data: any): Promise<any> {
    const response = await this.api.patch(`/srs-evaluation-committee-member/${groupId}/`, data);
    return response.data;
  }

  // SDD Evaluations
  async getSDDEvaluationSupervisor(groupId: number): Promise<any> {
    const response = await this.api.get(`/sdd-evaluation-supervisor/${groupId}/`);
    return response.data;
  }

  async updateSDDEvaluationSupervisor(groupId: number, data: any): Promise<any> {
    const response = await this.api.patch(`/sdd-evaluation-supervisor/${groupId}/`, data);
    return response.data;
  }

  async getSDDEvaluationCommitteeMember(groupId: number): Promise<any> {
    const response = await this.api.get(`/sdd-evaluation-committee-member/${groupId}/`);
    return response.data;
  }

  async updateSDDEvaluationCommitteeMember(groupId: number, data: any): Promise<any> {
    const response = await this.api.patch(`/sdd-evaluation-committee-member/${groupId}/`, data);
    return response.data;
  }

  // Evaluation 3
  async getEvaluation3Supervisor(groupId: number): Promise<any> {
    const response = await this.api.get(`/evaluation3-supervisor/${groupId}/`);
    return response.data;
  }

  async updateEvaluation3Supervisor(groupId: number, data: any): Promise<any> {
    const response = await this.api.patch(`/evaluation3-supervisor/${groupId}/`, data);
    return response.data;
  }

  async getEvaluation3CommitteeMember(groupId: number): Promise<any> {
    const response = await this.api.get(`/evaluation3-committee-member/${groupId}/`);
    return response.data;
  }

  async updateEvaluation3CommitteeMember(groupId: number, data: any): Promise<any> {
    const response = await this.api.patch(`/evaluation3-committee-member/${groupId}/`, data);
    return response.data;
  }

  // Evaluation 4
  async getEvaluation4Supervisor(groupId: number): Promise<any> {
    const response = await this.api.get(`/evaluation4-supervisor/${groupId}/`);
    return response.data;
  }

  async updateEvaluation4Supervisor(groupId: number, data: any): Promise<any> {
    const response = await this.api.patch(`/evaluation4-supervisor/${groupId}/`, data);
    return response.data;
  }

  async getEvaluation4CommitteeMember(groupId: number): Promise<any> {
    const response = await this.api.get(`/evaluation4-committee-member/${groupId}/`);
    return response.data;
  }

  async updateEvaluation4CommitteeMember(groupId: number, data: any): Promise<any> {
    const response = await this.api.patch(`/evaluation4-committee-member/${groupId}/`, data);
    return response.data;
  }

  // Chat
  async getChatMessages(groupId: number, page?: number): Promise<{ results: ChatMessage[]; count: number; next: string | null; previous: string | null }> {
    const params: any = { group: groupId };
    if (page) params.page = page;
    const response = await this.api.get<{ results: ChatMessage[]; count: number; next: string | null; previous: string | null } | ChatMessage[]>('/chatroom/', { params });
    // Handle paginated response
    if (response.data && typeof response.data === 'object' && 'results' in response.data) {
      return response.data as { results: ChatMessage[]; count: number; next: string | null; previous: string | null };
    }
    // Legacy non-paginated response
    const messages = Array.isArray(response.data) ? response.data : [];
    return { results: messages, count: messages.length, next: null, previous: null };
  }

  async sendChatMessage(data: { group: number; message: string }): Promise<ChatMessage> {
    const response = await this.api.post<ChatMessage>('/chatroom/', data);
    return response.data;
  }

  async sendChatMessageWithAttachment(formData: FormData): Promise<ChatMessage> {
    const response = await this.api.post<ChatMessage>('/chatroom/', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    });
    return response.data;
  }

  async deleteChatMessage(messageId: number): Promise<void> {
    await this.api.delete(`/chatroom/${messageId}/`);
  }

  // UTC Supervisor Advising Group & Group Chat
  async getSupervisorGroupInfo(): Promise<{
    has_group: boolean;
    group_name?: string;
    message?: string;
    supervisor?: {
      id: number;
      user_id: number;
      name: string;
      academic_title: string;
      department: string;
      email: string;
      research_interest?: string;
    };
    members?: Array<{
      student_id: number;
      user_id: number;
      username: string;
      full_name: string;
      registration_no: string;
      department: string;
      email: string;
      phone?: string;
      topic_title: string;
      status: string;
      review_status?: string;
      is_current_user: boolean;
    }>;
    total_members?: number;
  }> {
    const response = await this.api.get('/supervisor-group/info/');
    return response.data;
  }

  async getSupervisorGroupMessages(): Promise<Array<{
    id: number;
    sender_id: number;
    sender_username: string;
    sender_name: string;
    sender_role: string;
    sender_role_label: string;
    message: string;
    attachment?: string | null;
    attachment_name?: string | null;
    attachment_type?: string | null;
    attachment_size?: number | null;
    reactions?: Record<string, string[]>;
    is_pinned?: boolean;
    reply_to?: { id: number; sender_name: string; message: string } | null;
    created_at: string;
    is_me: boolean;
  }>> {
    const response = await this.api.get('/supervisor-group/messages/');
    return Array.isArray(response.data) ? response.data : [];
  }

  async sendSupervisorGroupMessage(payload: FormData | { message: string; reply_to_id?: number }): Promise<any> {
    if (payload instanceof FormData) {
      const response = await this.api.post('/supervisor-group/messages/', payload, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      return response.data;
    }
    const response = await this.api.post('/supervisor-group/messages/', payload);
    return response.data;
  }

  async deleteSupervisorGroupMessage(messageId: number): Promise<void> {
    await this.api.delete(`/supervisor-group/messages/${messageId}/`);
  }

  async toggleSupervisorGroupMessageReaction(messageId: number, emoji: string): Promise<{ message_id: number; reactions: Record<string, string[]> }> {
    const response = await this.api.post(`/supervisor-group/messages/${messageId}/react/`, { emoji });
    return response.data;
  }

  async togglePinSupervisorGroupMessage(messageId: number): Promise<{ message_id: number; is_pinned: boolean; message: string }> {
    const response = await this.api.post(`/supervisor-group/messages/${messageId}/pin/`);
    return response.data;
  }

  async downloadFile(fileUrl: string, fileName?: string): Promise<void> {
    if (!fileUrl) {
      throw new Error('Đường dẫn tệp không hợp lệ.');
    }

    // Determine target URL for authenticated this.api client
    const targetUrl = normalizeMediaUrl(fileUrl);

    try {
      // Use this.api with responseType: 'blob' so request interceptor attaches Authorization: Bearer
      // and response interceptor automatically handles 401 token refresh!
      const requestConfig: { responseType: 'blob'; baseURL?: string } = { responseType: 'blob' };
      if (targetUrl.startsWith('/')) {
        requestConfig.baseURL = '';
      }
      const response = await this.api.get(targetUrl, requestConfig);

      // Extract filename from Content-Disposition header if available
      let resolvedFileName = fileName;
      if (!resolvedFileName) {
        const disposition = response.headers?.['content-disposition'];
        if (disposition) {
          const utf8Match = disposition.match(/filename\*=utf-8''([^;]+)/i);
          if (utf8Match && utf8Match[1]) {
            resolvedFileName = decodeURIComponent(utf8Match[1]);
          } else {
            const match = disposition.match(/filename=["']?([^"';]+)["']?/i);
            if (match && match[1]) {
              resolvedFileName = match[1];
            }
          }
        }
      }

      if (!resolvedFileName) {
        resolvedFileName = fileUrl.split('/').pop()?.split('?')[0] || 'downloaded_file';
      }

      const blob = new Blob([response.data], {
        type: response.headers?.['content-type'] || 'application/octet-stream',
      });
      const blobUrl = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = blobUrl;
      a.download = resolvedFileName;
      document.body.appendChild(a);
      a.click();
      setTimeout(() => window.URL.revokeObjectURL(blobUrl), 1000);
      document.body.removeChild(a);
    } catch (err: any) {
      let errorMessage = 'Không thể tải tệp tin. Vui lòng thử lại sau.';
      const resData = err.response?.data;
      if (resData && typeof resData.text === 'function') {
        try {
          const text = await resData.text();
          const json = JSON.parse(text);
          errorMessage = json.detail || json.message || text;
        } catch {
          // not JSON
        }
      } else if (resData?.detail) {
        errorMessage = resData.detail;
      } else if (err.response?.status === 401) {
        errorMessage = 'Phiên làm việc đã hết hạn. Vui lòng đăng nhập lại.';
      } else if (err.response?.status === 403) {
        errorMessage = 'Bạn không có quyền truy cập tệp tin này.';
      } else if (err.response?.status === 404) {
        errorMessage = 'Tệp tin không tồn tại hoặc đã bị xóa.';
      } else if (err.message) {
        errorMessage = err.message;
      }
      const wrappedErr = new Error(errorMessage) as Error & { userMessage?: string };
      wrappedErr.userMessage = errorMessage;
      throw wrappedErr;
    }
  }

  // Templates
  async getTemplates(templateType: string = 'all', semester?: string): Promise<any[]> {
    const params = semester ? { semester } : {};
    const response = await this.api.get<any[] | { results: any[] }>(`/srs_template/${templateType}/`, { params });
    // Handle paginated response
    if (Array.isArray(response.data)) {
      return response.data;
    } else if (response.data.results) {
      return response.data.results;
    }
    return [];
  }

  async uploadTemplate(
    templateType: string,
    data: FormData,
    onProgress?: (progressEvent: any) => void,
    signal?: AbortSignal
  ): Promise<any> {
    const response = await this.api.post(`/srs_template/${templateType}/`, data, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
      timeout: 120000,
      onUploadProgress: onProgress,
      signal: signal,
    });
    return response.data;
  }

  // Export
  async exportReport(): Promise<Blob> {
    const response = await this.api.get('/export/report/', {
      responseType: 'blob',
    });
    return response.data;
  }

  // ==================== Notifications ====================

  async getNotifications(params?: {
    page?: number;
    is_read?: boolean;
    type?: string;
  }): Promise<PaginatedResponse<Notification>> {
    const response = await this.api.get<PaginatedResponse<Notification>>('/notifications/', { params });
    return response.data;
  }

  async getUnreadNotificationCount(): Promise<NotificationUnreadCount> {
    const response = await this.api.get<NotificationUnreadCount>('/notifications/unread-count/');
    return response.data;
  }

  async markNotificationsAsRead(notificationIds?: number[]): Promise<{ message: string; updated_count: number }> {
    const response = await this.api.post<{ message: string; updated_count: number }>(
      '/notifications/mark-read/',
      notificationIds ? { notification_ids: notificationIds } : {}
    );
    return response.data;
  }

  async getNotification(id: number): Promise<Notification> {
    const response = await this.api.get<Notification>(`/notifications/${id}/`);
    return response.data;
  }

  async deleteNotification(id: number): Promise<void> {
    await this.api.delete(`/notifications/${id}/`);
  }

  async deleteAllNotifications(): Promise<{ message: string; deleted_count: number }> {
    const response = await this.api.delete<{ message: string; deleted_count: number }>('/notifications/delete-all/');
    return response.data;
  }

  async getNotificationPreferences(): Promise<NotificationPreference> {
    const response = await this.api.get<NotificationPreference>('/notifications/preferences/');
    return response.data;
  }

  async updateNotificationPreferences(preferences: Partial<NotificationPreference>): Promise<NotificationPreference> {
    const response = await this.api.patch<NotificationPreference>('/notifications/preferences/', preferences);
    return response.data;
  }

  // ==================== Analytics ====================

  async getSupervisorAnalytics(): Promise<SupervisorAnalytics> {
    const response = await this.api.get<SupervisorAnalytics>('/supervisor/analytics/');
    return response.data;
  }

  async getCommitteeMemberAnalytics(): Promise<CommitteeMemberAnalytics> {
    const response = await this.api.get<CommitteeMemberAnalytics>('/committee-member/analytics/');
    return response.data;
  }

  // ==================== Audit Logs ====================

  async getAuditLogs(params?: {
    page?: number;
    evaluation_type?: string;
    action_type?: string;
    group?: number;
    user?: number;
    from_date?: string;
    to_date?: string;
  }): Promise<PaginatedResponse<AuditLog>> {
    const response = await this.api.get<PaginatedResponse<AuditLog>>('/audit-logs/', { params });
    return response.data;
  }

  async getAuditLogsByGroup(groupId: number, page = 1): Promise<PaginatedResponse<AuditLog>> {
    const response = await this.api.get<PaginatedResponse<AuditLog>>(`/audit-logs/group/${groupId}/`, {
      params: { page }
    });
    return response.data;
  }

  async getAuditLogStats(): Promise<AuditLogStats> {
    const response = await this.api.get<AuditLogStats>('/audit-logs/stats/');
    return response.data;
  }

  async exportAuditLogs(params?: Record<string, unknown>): Promise<Blob> {
    const response = await this.api.get('/audit-logs/export/', {
      params,
      responseType: 'blob',
    });
    return response.data;
  }

  async toggleCouncilLock(councilId: number, isLocked: boolean): Promise<any> {
    const response = await this.api.post('/council/toggle-lock/', {
      council_id: councilId,
      lock: isLocked,
    });
    return response.data;
  }

  // ==================== External Examiner API ====================

  // External Login
  async externalExaminerLogin(email: string, password: string): Promise<LoginResponse> {
    const response = await this.api.post<LoginResponse>('/external/login/', {
      email,
      password,
    });
    return response.data;
  }

  // External Profile
  async getExternalProfile(): Promise<ExternalExaminer> {
    const response = await this.api.get<ExternalExaminer>('/external/profile/');
    return response.data;
  }

  async updateExternalProfile(data: Partial<ExternalExaminer>): Promise<ExternalExaminer> {
    const response = await this.api.patch<ExternalExaminer>('/external/profile/', data);
    return response.data;
  }

  // External Dashboard
  async getExternalDashboard(): Promise<ExternalDashboardData> {
    const response = await this.api.get<ExternalDashboardData>('/external/dashboard/');
    return response.data;
  }

  // External Examiners List (for committee)
  async getExternalExaminers(params?: {
    institution?: string;
    designation?: string;
    is_active?: boolean;
  }): Promise<PaginatedResponse<ExternalExaminerListItem>> {
    const response = await this.api.get<PaginatedResponse<ExternalExaminerListItem>>('/external/examiners/', { params });
    return response.data;
  }

  // External Groups
  async getExternalGroups(params?: {
    semester?: string;
    status?: string;
    external_examiner?: number;
  }): Promise<PaginatedResponse<ExternalGroup>> {
    const response = await this.api.get<PaginatedResponse<ExternalGroup>>('/external/groups/', { params });
    return response.data;
  }

  async getExternalGroup(id: number): Promise<ExternalGroupDetail> {
    const response = await this.api.get<ExternalGroupDetail>(`/external/groups/${id}/`);
    return response.data;
  }

  async createExternalGroup(data: ExternalGroupCreate): Promise<ExternalGroup> {
    const response = await this.api.post<ExternalGroup>('/external/groups/', data);
    return response.data;
  }

  async updateExternalGroup(id: number, data: Partial<ExternalGroupCreate>): Promise<ExternalGroup> {
    const response = await this.api.patch<ExternalGroup>(`/external/groups/${id}/`, data);
    return response.data;
  }

  async deleteExternalGroup(id: number): Promise<void> {
    await this.api.delete(`/external/groups/${id}/`);
  }

  // External Group Assignments
  async getExternalGroupStudents(groupId: number): Promise<ExternalGroupAssignment[]> {
    const response = await this.api.get<ExternalGroupAssignment[]>(
      `/external/groups/${groupId}/students/`
    );
    return response.data;
  }

  async getAvailableGroupsForExternal(params?: {
    semester?: string;
    completed_internal?: string;
  }): Promise<PaginatedResponse<SupervisorOfStudentGroup>> {
    const response = await this.api.get<PaginatedResponse<SupervisorOfStudentGroup>>(
      '/external/available-groups/',
      { params }
    );
    return response.data;
  }

  async createExternalAssignment(data: {
    external_group: number;
    supervisor_group: number;
    slot_number?: number;
    slot_time?: string;
  }): Promise<ExternalGroupAssignment> {
    const response = await this.api.post<ExternalGroupAssignment>(
      '/external/assignments/',
      data
    );
    return response.data;
  }

  async deleteExternalAssignment(id: number): Promise<void> {
    await this.api.delete(`/external/assignments/${id}/`);
  }

  // External Evaluations
  async getExternalEvaluations(): Promise<ExternalEvaluation[]> {
    const response = await this.api.get<ExternalEvaluation[]>('/external/evaluations/');
    return response.data;
  }

  async getExternalEvaluation(id: number): Promise<ExternalEvaluation> {
    const response = await this.api.get<ExternalEvaluation>(`/external/evaluations/${id}/`);
    return response.data;
  }

  async createExternalEvaluation(data: ExternalEvaluationCreate): Promise<ExternalEvaluation> {
    const response = await this.api.post<ExternalEvaluation>(
      '/external/evaluations/create/',
      data
    );
    return response.data;
  }

  async updateExternalEvaluation(
    id: number,
    data: Partial<ExternalEvaluationCreate>
  ): Promise<ExternalEvaluation> {
    const response = await this.api.patch<ExternalEvaluation>(
      `/external/evaluations/${id}/`,
      data
    );
    return response.data;
  }

  // Student External Evaluation View
  async getStudentExternalEvaluation(): Promise<ExternalEvaluation | null> {
    try {
      const response = await this.api.get<ExternalEvaluation>('/student/external-evaluation/');
      return response.data;
    } catch (error: any) {
      if (error.response?.status === 404) {
        return null;
      }
      throw error;
    }
  }

  // Evaluation Schedules
  async getEvaluationSchedules(params?: {
    type?: string;
    semester?: string;
    status?: string;
    upcoming?: string;
  }): Promise<PaginatedResponse<EvaluationSchedule>> {
    const response = await this.api.get<PaginatedResponse<EvaluationSchedule>>('/schedules/', { params });
    return response.data;
  }

  async getEvaluationSchedule(id: number): Promise<EvaluationSchedule> {
    const response = await this.api.get<EvaluationSchedule>(`/schedules/${id}/`);
    return response.data;
  }

  async createEvaluationSchedule(data: EvaluationScheduleCreate): Promise<EvaluationSchedule> {
    const response = await this.api.post<EvaluationSchedule>('/schedules/', data);
    return response.data;
  }

  async updateEvaluationSchedule(id: number, data: Partial<EvaluationScheduleCreate>): Promise<EvaluationSchedule> {
    const response = await this.api.patch<EvaluationSchedule>(`/schedules/${id}/`, data);
    return response.data;
  }

  async deleteEvaluationSchedule(id: number): Promise<void> {
    await this.api.delete(`/schedules/${id}/`);
  }

  // Consolidated Report Export
  async downloadConsolidatedReport(): Promise<void> {
    const response = await this.api.get('/export/consolidated-report/', {
      responseType: 'blob',
    });
    const url = window.URL.createObjectURL(new Blob([response.data]));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', 'consolidated_evaluations.xlsx');
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  // Bug Report / User Feedback
  async submitBugReport(formData: FormData): Promise<{ message: string; report: any }> {
    const response = await this.api.post<{ message: string; report: any }>('/bug-reports/', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return response.data;
  }

  // Global Search & Council Management
  async globalSearch(q: string, type = 'all'): Promise<any> {
    const response = await this.api.get('/global-search/', {
      params: { q, type }
    });
    return response.data;
  }

  async getCouncilConflicts(params?: { council_id?: number; batch_id?: number }): Promise<any> {
    const response = await this.api.get('/council/conflicts/', { params });
    return response.data;
  }

  async assignProjectToCouncil(projectId: number, councilId: number | null, force = false): Promise<any> {
    const response = await this.api.post('/council/assign-project/', {
      project_id: projectId,
      council_id: councilId,
      force
    });
    return response.data;
  }

  async assignMemberToCouncil(councilId: number, userId: number, role = 'MEMBER', force = false): Promise<any> {
    const response = await this.api.post('/council/assign-member/', {
      council_id: councilId,
      user_id: userId,
      role,
      force
    });
    return response.data;
  }

  // ==================== UTC Graduation Workflow API Methods ====================
  async exportOutlinePdf(projectId: number): Promise<Blob> {
    const response = await this.api.get(`/graduation-project/${projectId}/export-outline-pdf/`, {
      responseType: 'blob',
    });
    return response.data;
  }

  async uploadSignedOutline(projectId: number, file: File): Promise<any> {
    const formData = new FormData();
    formData.append('signed_outline_file', file);
    const response = await this.api.post(`/graduation-project/${projectId}/upload-signed-outline/`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return response.data;
  }

  async submitTopicDraft(data: { project_id: number; topic_title_vi: string; topic_title_en?: string }): Promise<any> {
    const response = await this.api.post('/graduation-project/topic-draft/', data);
    return response.data;
  }

  async confirmTopicBySupervisor(data: { project_id: number; topic_title_vi?: string; topic_title_en?: string }): Promise<any> {
    const response = await this.api.post('/graduation-project/confirm-topic/', data);
    return response.data;
  }

  async submitTaskDeliverable(taskId: number, data: FormData): Promise<any> {
    const response = await this.api.post(`/student/tasks/${taskId}/submit-deliverable/`, data, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return response.data;
  }

  async supervisorReviewTask(taskId: number, data: { verdict: 'ACCEPTED' | 'REVISION_REQUIRED'; supervisor_notes?: string }): Promise<any> {
    const response = await this.api.post(`/supervisor/tasks/${taskId}/review/`, data);
    return response.data;
  }

  async confirmStage5Completion(projectId: number): Promise<any> {
    const response = await this.api.post(`/supervisor/projects/${projectId}/complete-stage-5/`);
    return response.data;
  }

  async getStudentDeferralRequests(): Promise<ThesisDeferralRequest[]> {
    const response = await this.api.get<ThesisDeferralRequest[]>('/student/deferral-request/');
    return response.data;
  }

  async submitStudentDeferralRequest(formData: FormData): Promise<ThesisDeferralRequest> {
    const response = await this.api.post<ThesisDeferralRequest>('/student/deferral-request/', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return response.data;
  }

  async adminApproveTopic(data: { project_id: number; decision: 'APPROVED' | 'REJECTED' | 'REVISION'; notes?: string }): Promise<any> {
    const response = await this.api.post('/graduation-project/admin-approve-topic/', data);
    return response.data;
  }

  async getAdminDeferralRequests(status?: string): Promise<ThesisDeferralRequest[]> {
    const params = status ? { status } : {};
    const response = await this.api.get<ThesisDeferralRequest[]>('/admin/deferral-request/list/', { params });
    return response.data;
  }

  async adminReviewDeferralRequest(requestId: number, data: { decision: 'APPROVED' | 'REJECTED'; admin_notes?: string }): Promise<any> {
    const response = await this.api.post(`/admin/deferral-request/${requestId}/review/`, data);
    return response.data;
  }

  async submitSupervisorDeferralFeedback(requestId: number, supervisorFeedback: string): Promise<any> {
    const response = await this.api.post(`/supervisor/deferral-request/${requestId}/feedback/`, {
      supervisor_feedback: supervisorFeedback,
    });
    return response.data;
  }

  async adminCreateDeferralRequest(data: {
    project_id?: number;
    student_id?: number;
    reason: string;
    admin_notes?: string;
    auto_approve?: boolean;
  }): Promise<any> {
    const response = await this.api.post('/admin/deferrals/', data);
    return response.data;
  }

  async exportCouncilMinutesPdf(councilId: number): Promise<Blob> {
    const response = await this.api.get(`/council/${councilId}/export-minutes-pdf/`, {
      responseType: 'blob',
    });
    return response.data;
  }

  async getCouncilMinutesSignatures(councilId: number, projectId?: number): Promise<any> {
    const params = projectId ? { project_id: projectId } : {};
    const response = await this.api.get(`/council/${councilId}/minutes-signatures/`, { params });
    return response.data;
  }

  async signCouncilMinutes(councilId: number, projectId: number, note = ''): Promise<any> {
    const response = await this.api.post(`/council/${councilId}/minutes-signatures/`, {
      project_id: projectId,
      note,
    });
    return response.data;
  }

  async getRoleHomeSummary(batchId?: number): Promise<any> {
    const params = batchId ? { batch_id: batchId } : {};
    const response = await this.api.get('/dashboard/home-summary/', { params });
    return response.data;
  }

  async requestPasswordReset(email: string): Promise<any> {
    const response = await this.api.post('/password/reset/', { email });
    return response.data;
  }

  async confirmPasswordReset(email: string, code: string, newPassword: string): Promise<any> {
    const response = await this.api.post('/password/reset/confirm/', {
      email,
      code,
      new_password: newPassword,
    });
    return response.data;
  }

  // ===== Tính năng mở rộng: phiên bản bài nộp, trùng đề tài, rubric, lịch, lưu trữ =====
  async getSubmissionVersions(projectId: number): Promise<SubmissionVersion[]> {
    const response = await this.api.get<SubmissionVersion[]>(`/graduation-project/${projectId}/submissions/`);
    return response.data;
  }

  async uploadSubmissionVersion(projectId: number, file: File, kind: SubmissionKind, note = ''): Promise<SubmissionVersion> {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('kind', kind);
    if (note) formData.append('note', note);
    const response = await this.api.post<SubmissionVersion>(`/graduation-project/${projectId}/submissions/`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return response.data;
  }

  async checkTopicSimilarity(title: string, projectId?: number): Promise<TopicSimilarityResult> {
    const params: Record<string, string | number> = { title };
    if (projectId) params.project_id = projectId;
    const response = await this.api.get<TopicSimilarityResult>('/topics/similarity-check/', { params });
    return response.data;
  }

  async getRubrics(params?: { role?: string; evaluator_role?: string; batch_id?: number }): Promise<any[]> {
    const query: Record<string, string | number> = {};
    const resolvedRole = params?.role || params?.evaluator_role;
    if (resolvedRole) query.role = resolvedRole;
    if (params?.batch_id !== undefined) query.batch_id = params.batch_id;
    const response = await this.api.get('/rubrics/', { params: query });
    return response.data;
  }

  async getProjectRubricScores(projectId: number): Promise<any> {
    const response = await this.api.get(`/graduation-project/${projectId}/rubric-scores/`);
    return response.data;
  }

  async submitRubricScore(projectId: number, data: { rubric_id: number; criterion_scores: Record<string, number>; comment?: string; criterion_comments?: Record<string, string>; is_draft?: boolean }): Promise<any> {
    const response = await this.api.post(`/graduation-project/${projectId}/rubric-scores/`, data);
    return response.data;
  }

  async downloadMyCalendar(): Promise<Blob> {
    const response = await this.api.get('/calendar/my.ics', { responseType: 'blob' });
    return response.data;
  }

  async getCalendarFeedUrl(rotate = false): Promise<{ feed_url: string }> {
    const response = rotate
      ? await this.api.post<{ feed_url: string }>('/calendar/feed-token/')
      : await this.api.get<{ feed_url: string }>('/calendar/feed-token/');
    return response.data;
  }

  async getThesisArchive(q?: string): Promise<any[]> {
    const response = await this.api.get('/archive/', { params: q ? { q } : {} });
    return response.data;
  }

  /**
   * Danh sách khối lượng công việc của giảng viên: đồ án được phân công theo vai trò.
   * Endpoint: GET /lecturer/workload/
   * Fallback: trả về [] nếu 404 (backend chưa triển khai).
   */
  async getLecturerWorkload(): Promise<LecturerWorkloadItem[]> {
    const response = await this.api.get<LecturerWorkloadItem[]>('/lecturer/workload/');
    return response.data;
  }

  /**
   * Yêu cầu kiểm tra lại tương đồng cho một phiên bản bài nộp.
   * Endpoint: POST /submissions/{id}/similarity-check/
   */
  async recheckSubmissionSimilarity(versionId: number): Promise<SubmissionVersion> {
    const response = await this.api.post<SubmissionVersion>(`/submissions/${versionId}/similarity-check/`);
    return response.data;
  }

  async reviewSubmissionVersion(
    versionId: number,
    verdict: 'APPROVED' | 'REVISION_REQUIRED',
    feedback = ''
  ): Promise<SubmissionVersion> {
    const response = await this.api.post<SubmissionVersion>(
      `/submissions/${versionId}/supervisor-review/`,
      { verdict, feedback }
    );
    return response.data;
  }

  // Utility
  async logout(): Promise<void> {
    try {
      await axios.post(`${API_BASE_URL}/token/logout/`, {}, { withCredentials: true });
    } catch (e) {
      // Ignore network errors during logout cleanup
    } finally {
      localStorage.removeItem('access_token');
      localStorage.removeItem('refresh_token');
      localStorage.removeItem('user_type');
    }
  }
}

export type SubmissionKind = 'OUTLINE' | 'REPORT' | 'SLIDES' | 'SOURCE' | 'OTHER';

export interface SubmissionVersion {
  id: number;
  kind: SubmissionKind;
  version_no: number;
  file_url: string | null;
  original_name: string;
  file_size: number;
  sha256: string;
  note: string;
  created_at: string;
  similarity_status: 'NOT_CHECKED' | 'CHECKED' | 'UNSUPPORTED';
  similarity_score: number | null;
  similarity_level?: 'LOW' | 'MEDIUM' | 'HIGH' | null;
  supervisor_review_status?: 'PENDING' | 'APPROVED' | 'REVISION_REQUIRED';
  supervisor_review_status_display?: string;
  supervisor_feedback?: string;
  reviewed_by?: string;
  reviewed_at?: string | null;
}

export interface TopicSimilarityResult {
  has_duplicate_risk: boolean;
  matches: Array<{ topic_title_vi: string; similarity: number; level: 'MEDIUM' | 'HIGH'; batch_code?: string; project_id?: number }>;
}

/** Một dòng trong bảng khối lượng công việc của giảng viên (GET /lecturer/workload/). */
export interface LecturerWorkloadItem {
  project_id: number;
  student_name: string;
  student_reg_no: string;
  topic_title_vi: string;
  status: string;
  batch_code: string;
  roles: Array<'SUPERVISOR' | 'REVIEWER' | 'COUNCIL'>;
  latest_submission: {
    id: number;
    kind: SubmissionKind;
    version_no: number;
    created_at: string;
    similarity_score: number | null;
    similarity_level: 'LOW' | 'MEDIUM' | 'HIGH' | null;
  } | null;
  my_rubric_status: 'MISSING' | 'DRAFT' | 'SUBMITTED';
  needs_reconciliation: boolean | null;
}

export const apiService = new ApiService();
export const apiClient = apiService.client;
