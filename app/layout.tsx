
// ############################################################################
// AI_HEADER: MODULE_APP_LAYOUT — root document shell.
// ROLE: Next.js RootLayout — owns HTML shell, Telegram/correlation bootstrap,
//   global client crash capture, release freshness guard, and Vercel-only analytics injection.
// DEPENDENCIES: next/font, @vercel/analytics/next, local modules.
// GRACE_ANCHORS: [ROOT_LAYOUT]
// SLICE: SLICE-FRONTEND-LAYOUT
// ############################################################################
// START_MODULE_CONTRACT: M-APP-LAYOUT
// purpose: Root document shell. Bootstraps Telegram WebApp, correlation init,
//   frontend error capture, release version checking, Vercel-only analytics,
//   and mounts children.
// owns:
//   - app/layout.tsx
// inputs: children — React node tree for the matched route.
// outputs: Full HTML document with metadata, fonts, scripts, and body.
// dependencies:
//   - @vercel/analytics/next (Analytics)
//   - next/font (Inter, Instrument_Serif, Lora)
//   - @/components/telegram-provider
//   - @/components/telegram-init
//   - @/components/correlation-init
//   - @/components/telemetry/frontend-error-capture (FrontendErrorCapture)
//   - @/components/release-version-check (ReleaseVersionCheck)
//   - @/lib/analytics/vercel (shouldRenderVercelAnalyticsFromEnv)
// side_effects: Preloads self-hosted Telegram WebApp SDK in <head>, injects Telegram
//   global, correlation tracking, error listeners, a client release freshness probe,
//   and Vercel Analytics <script> tag exclusively in Vercel deployments.
// emitted_logs: frontend.runtime_failed, frontend.promise_rejected
// invariants:
//   - Analytics renders only when shouldRenderVercelAnalyticsFromEnv() returns true.
//   - No direct business API fetch owned by RootLayout.
//   - ReleaseVersionCheck is mounted inside TelegramProvider and never blocks content.
//   - Pre-injected window.Telegram.WebApp is preserved only when window.__E2E_TG_STUB is set or when pre-existing WebApp.initData is non-empty while incoming WebApp.initData is empty.
// failure_policy: fail closed — analytics never renders outside actual Vercel.
// END_MODULE_CONTRACT: M-APP-LAYOUT
import type { Metadata, Viewport } from "next"
import { Inter, Instrument_Serif, Lora } from "next/font/google"
import { Analytics } from "@vercel/analytics/next"
import { TelegramProvider } from "@/components/telegram-provider"
import { TelegramInit } from "@/components/telegram-init"
import { CorrelationInit } from "@/components/correlation-init"
import { FrontendErrorCapture } from "@/components/telemetry/frontend-error-capture"
import { ReleaseVersionCheck } from "@/components/release-version-check"
import { shouldRenderVercelAnalyticsFromEnv } from "@/lib/analytics/vercel"
import "./globals.css"

const inter = Inter({
  subsets: ["latin", "cyrillic"],
  variable: "--font-sans",
  display: "swap",
})

const instrumentSerif = Instrument_Serif({
  subsets: ["latin"],
  weight: "400",
  style: ["normal", "italic"],
  variable: "--font-serif-display",
  display: "swap",
})

const loraSerif = Lora({
  subsets: ["latin", "cyrillic"],
  weight: ["400", "500"],
  style: ["normal", "italic"],
  variable: "--font-serif-cyrillic",
  display: "swap",
})

export const metadata: Metadata = {
  title: "Today — астрологический навигатор дня",
  description:
    "Персональный разбор дня: что сегодня происходит, как это проявляется у тебя, какие силы формируют день.",
}

export const viewport: Viewport = {
  themeColor: "#f6f3ec",
  width: "device-width",
  initialScale: 1,
  maximumScale: 1,
  userScalable: false,
  viewportFit: "cover",
}

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode
}>) {
  return (
    <html lang="ru" className="bg-background">
      <head>
        <meta httpEquiv="Cache-Control" content="no-cache, no-store, must-revalidate" />
        <meta httpEquiv="Pragma" content="no-cache" />
        <meta httpEquiv="Expires" content="0" />
        <script
          id="telegram-web-app-sdk-guard"
          dangerouslySetInnerHTML={{
            __html:
              "if(window.Telegram&&window.Telegram.WebApp){var _w=window.Telegram.WebApp;Object.defineProperty(window.Telegram,'WebApp',{get:function(){return _w;},set:function(v){if(window.__E2E_TG_STUB||(_w&&_w.initData&&!(v&&v.initData)))return;_w=v;},configurable:true});}var _tgMark=function(e){if(e&&e.target&&e.target.id==='telegram-web-app-sdk')window.__tgSdkSettled=true;};document.addEventListener('load',_tgMark,true);document.addEventListener('error',_tgMark,true);",
          }}
        />
        <script id="telegram-web-app-sdk" src="/telegram-web-app.js" defer />
      </head>
      <body
        className={`${inter.variable} ${instrumentSerif.variable} ${loraSerif.variable} font-sans antialiased`}
      >
        <TelegramProvider>
          <TelegramInit />
          <CorrelationInit />
          <FrontendErrorCapture />
          <ReleaseVersionCheck />
          {children}
        </TelegramProvider>
        {shouldRenderVercelAnalyticsFromEnv() && <Analytics />}
      </body>
    </html>
  )
}
