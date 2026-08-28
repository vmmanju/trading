/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_GOOGLE_CLIENT_ID: string
  readonly VITE_API_BASE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

// Google Identity Services (GIS) type stubs
interface GoogleAccountsIdConfig {
  client_id: string
  callback: (response: { credential: string }) => void
  auto_select?: boolean
}

interface GoogleAccountsIdButtonConfig {
  theme?: 'outline' | 'filled_blue' | 'filled_black'
  size?: 'large' | 'medium' | 'small'
  text?: string
  shape?: 'rectangular' | 'pill' | 'circle' | 'square'
  width?: number
}

interface Window {
  google?: {
    accounts?: {
      id: {
        initialize: (config: GoogleAccountsIdConfig) => void
        renderButton: (parent: HTMLElement, config: GoogleAccountsIdButtonConfig) => void
        prompt: () => void
        disableAutoSelect: () => void
      }
    }
  }
}
