import { Component, type ErrorInfo, type ReactNode } from "react";
import { AlertOctagon } from "lucide-react";

interface Props {
  children: ReactNode;
}

interface State {
  error: Error | null;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // Avoid noisy logs in tests; the console.error here gives ops a trail
    // when paired with the embedded source map.
    // eslint-disable-next-line no-console
    console.error("Uncaught error in console UI", error, info.componentStack);
  }

  private handleReset = () => {
    this.setState({ error: null });
  };

  render(): ReactNode {
    if (this.state.error) {
      return (
        <div className="error-boundary">
          <AlertOctagon size={32} aria-hidden />
          <h2>The console hit an unexpected error.</h2>
          <p>
            We logged the stack trace and won't retry automatically. Reload the page
            or click "Reset" to clear local state. If this keeps happening, capture
            the request ID from the browser's network panel and forward it to ops.
          </p>
          <pre className="error-boundary-trace">{this.state.error.message}</pre>
          <button type="button" onClick={this.handleReset} className="primary">
            Reset
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
