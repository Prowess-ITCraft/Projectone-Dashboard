import { Component } from 'react';

export const WENT_WRONG = 'Something went wrong. Please reload.';

/* Catches an error thrown while rendering its children and shows `fallback` instead, so one broken part never blanks the page */
export class ErrorBoundary extends Component {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}
