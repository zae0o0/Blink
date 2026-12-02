
"""BioSentry application entry point."""

from app.frontend.dashboard import BioSentryDashboard


def main():
    app = BioSentryDashboard()
    app.mainloop()


if __name__ == "__main__":
    main()
