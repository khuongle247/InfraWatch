export function Button({
  variant = 'secondary',
  className = '',
  type = 'button',
  children,
  ...props
}) {
  return (
    <button
      className={`button button-${variant}${className ? ` ${className}` : ''}`}
      type={type}
      {...props}
    >
      {children}
    </button>
  );
}
