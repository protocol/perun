### Fixed
- The bundled log rules (`perun.{js,py,go}.log-sensitive`) now report an email, phone number or date of birth written as `user?.email`, `user["email"]`, `user.get("email")`, `emailAddress` or an exported field such as `CustomerEmail`. Names that say something else, such as `emailSent`, `emailCount`, `emailTemplate`, `errMissingEmail` or `maskedEmail`, are not reported.
