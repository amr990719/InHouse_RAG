import { configureStore, createSlice, type PayloadAction } from "@reduxjs/toolkit";
import { useDispatch, useSelector, type TypedUseSelectorHook } from "react-redux";
import { api } from "@inhouse/api-client";

export interface SessionUser {
  id: string;
  email: string;
}

interface SessionState {
  user: SessionUser | null;
}

const sessionSlice = createSlice({
  name: "session",
  initialState: { user: null } as SessionState,
  reducers: {
    signedIn: (state, action: PayloadAction<SessionUser>) => {
      state.user = action.payload;
    },
    signedOut: (state) => {
      state.user = null;
    },
  },
});

export const { signedIn, signedOut } = sessionSlice.actions;

/** A plan or tenant-state refusal from the backend (HTTP 402 or 403), shown in LimitDialog. */
export interface LimitInfo {
  code: string;
  limit?: string;
  used?: number;
  max?: number;
  plan?: string;
  message: string;
}

const limitSlice = createSlice({
  name: "limit",
  initialState: { info: null } as { info: LimitInfo | null },
  reducers: {
    limitHit: (state, action: PayloadAction<LimitInfo>) => {
      state.info = action.payload;
    },
    limitDismissed: (state) => {
      state.info = null;
    },
  },
});
export const { limitHit, limitDismissed } = limitSlice.actions;

export function makeStore() {
  return configureStore({
    reducer: {
      [api.reducerPath]: api.reducer,
      session: sessionSlice.reducer,
      limit: limitSlice.reducer,
    },
    middleware: (getDefault) => getDefault().concat(api.middleware),
  });
}

export type AppStore = ReturnType<typeof makeStore>;
export type RootState = ReturnType<AppStore["getState"]>;
export type AppDispatch = AppStore["dispatch"];

export const useAppDispatch: () => AppDispatch = useDispatch;
export const useAppSelector: TypedUseSelectorHook<RootState> = useSelector;
