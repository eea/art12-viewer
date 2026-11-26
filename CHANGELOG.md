Changelog
=========

2.9.0 (2026-11-26)
------------------
* Hash local passwords with argon2; existing passwords keep working and are
  upgraded automatically at the user's next login
* Stop storing a local copy of EIONET users' passwords and remove the
  existing ones (migration 0027, also widens the password column)
* Limit login attempts per IP (``LOGIN_RATE_LIMIT``, default
  ``10 per minute;50 per hour``); new ``PROXY_FIX_X_FOR`` setting to use the
  real client IP behind the ingress
* Add a timeout to LDAP logins (``EEA_LDAP_TIMEOUT``, default 10s); local
  accounts can still log in when LDAP is down
* Fix the species summary page hanging when the factsheet PDF server does
  not respond (``PDF_URL_TIMEOUT``, default 5s; results cached for
  ``PDF_URL_CACHE_SECONDS``, default 600)
  [dianaboiangiu]

2.8.1 (2026-11-16)
------------------
* Fix build
  [dianaboiangiu]

2.8.0 (2026-11-16)
------------------
* Upgrade backend packages to the latest versions (Flask 3.1.3,
  SQLAlchemy 2.0.57, Flask-Security 5.9.2, Flask-Admin 2.2.1, WTForms 3.3.2,
  pandas 3.1.1, gunicorn 27.0.1 etc.); replace passlib with libpass
* Replace the deprecated raven client with sentry-sdk
* Upgrade frontend libraries: jQuery 3.7.1, PowerTip 1.3.2, select2 4.1.0
  (loaded with SRI hashes); remove unused jquery.chained.remote and the
  old jQuery 1.10.2 CDN include
* Security fixes: validate the login form and reject empty passwords,
  escape the username in the LDAP DN, stop EIONET users from logging in
  with a stale local password, escape HTML in data sheet info and
  subpopulation fields, remove unneeded ``|safe`` filters from templates
* Replace Travis with a GitHub Actions workflow that runs the tests with
  coverage; fix outdated test factories and add login/escaping tests
* ``import_new_data_v2``: skip columns that are not part of the model, add
  ``--replace`` option to overwrite existing rows for the imported period,
  run the import in a single transaction
* Hide the audit trail (button, intro text and page) from anonymous users
  while the EU assessments of a period are not public, so the 2019-2024
  Member State data can be opened before the EU level
  [dianaboiangiu]

2.7.8 (2025-09-29)
------------------
* Remove wkhtmltopdf from Dockerfile
  [dianaboiangiu]

2.7.7 (2024-11-13)
------------------
* Implement changes for factsheets storage change
  [dianaboiangiu]

2.7.6 (2024-10-29)
------------------
* Upgrade Werkzeug to the latest version
  [dianaboiangiu]

2.7.5 (2024-10-29)
------------------
* Upgrade packages to the latest versions
  [dianaboiangiu]

2.7.4 (2024-05-14)
------------------
* Fix errors on bad parameters
  [dianaboiangiu]

2.7.3 (2022-10-04)
------------------
* Fix typo in mail address
  [dianaboiangiu]

2.7.2 (2022-09-05)
------------------
* Add command for publishing data sheets
  [dianaboiangiu]

2.7.1 (2021-08-30)
------------------
* Fix models overlap warnings
  [dianaboiangiu]

2.7.0 (2021-08-25)
------------------
* Upgrade packages to the latest version available
* Format code using black and flake8
* Switch from using MYSQL database to using Postgres
  [dianaboiangiu]

2.6.7 (2021-07-30)
------------------
* Add clarifying text for periods 0712 and 0712bis
  [dianaboiangiu]

2.6.6 (2021-03-16)
------------------
* Add import script for sensitive data
  [dianaboiangiu]

2.6.5 (2021-03-16)
-----------------
* Update maps
  [dianaboiangiu]

2.6.4 (2021-02-26)
-----------------
* Change warning for Romania
  [dianaboiangiu]

2.6.3 (2020-10-26)
-----------------
* Disable download factsheets for period 2013
  [dianaboiangiu]

2.6.2 (2020-10-20)
-----------------
* Insert audit trails for 2013 period
* Add methodolgy and guideline/add note for period 2013
  [dianaboiangiu]

2.6.1 (2020-09-29)
-----------------
* Fix progress page links to summary
  [dianaboiangiu]

2.6.0(2020-09-03)
-----------------
* Prepared for period 2013-2018
  [dianaboiangiu]

2.5.5(2019-06-09)
----------------------
* Fixed security issues
* Fixed tests
* Added newer docker-compose installation
  [dianaboiangiu]

2.5.4(2019-06-09)
----------------------
* Fix tests
* Use Eionet password reset link
  [dianaboiangiu]

2.5.3(2019-06-26)
----------------------
* Add missing template
  [dianaboiangiu]

2.5.2(2019-06-26)
----------------------
* Remove Eionet header and footer
* Handle LDAP authentication in application
  [dianaboiangiu]

2.5.1(2019-09-13)
----------------------
* Center align application
  [dianaboiangiu]

2.5.0(2019-09-12)
----------------------
* Add collect static
* Switch application to new plone header and footer
  [dianaboiangiu]

2.4.8(2018-09-17)
----------------------
* Disable factsheets download for non-native species which have a native version
  [dianaboiangiu]

2.4.7(2018-09-14)
----------------------
* Download factsheets from external source
  [dianaboiangiu]

2.4.6 (2018-09-12)
----------------------
* Simulate collect static in docker entrypoint
  [dianaboiangiu]

2.4.5 (2018-09-05)
----------------------
* Remove period 2012bis from progress page
  [dianaboiangiu]

2.4.4 (2018-08-28)
----------------------
* Set new wordings
  [dianaboiangiu]

2.4.3 (2018-08-06)
----------------------
* Fix ajax links
 [dianaboiangiu]
 
2.4.2 (2018-07-30)
----------------------
* Use new mysqlclient package
 [dianaboiangiu]
 
2.4.1 (2018-07-26)
----------------------
* Refactor import greece script for production environment
 [dianaboiangiu]

2.4.0 (2018-05-29)
----------------------
* Refactor import greece script
 [dianaboiangiu]

2.3.5 (2018-03-13)
----------------------
* Add filter on reports page
 [dianaboiangiu]

2.3.4 (2018-03-12)
----------------------
* Keep subject options selected on period change
 [dianaboiangiu]

2.3.3 (2018-03-12)
----------------------
* Improve period filter
 [dianaboiangiu]

2.3.2 (2018-03-12)
----------------------
* Rename database
 [nico4]

2.3.1 (2018-03-12)
----------------------
* Docker follow redirect on linux package download
 [nico4]

2.3 (2018-02-23)
-----------------------
* Prepare Greece import
 [dianaboiangiu]

2.2 (2017-06-08)
-----------------------
* Rename database
 [nico4]

2.1 (2017-05-11)
-----------------------
* Missing factsheets in dockerized article 17 si article 12
  - installed wkhtmltopdf
  - used mysql 5.6 - DO NOT upgrade to 5.7 since MySQL 5.7.5+ changed the way
    GROUP BY behaved in order to be SQL99 compliant
    (where in previous versions it was not).
  - created volumes for maps and factsheets
  [chiridra refs #84975]

2.0 - (2017-05-08)
------------------
* Dockerise Article 12 consultation tool
  - discarded waitress and supervisor and used gunicorn
  - loaded settings from environment
  - major changes to Docker file: added docker-entrypoint script for
    running the app
  - added docker compose files version 2 for production and devel
    environments
  - added CHANGELOG.md file for tracking changes and keeping versions
  [chiridra refs #81736]

1.0 - (2013-01-01)
------------------
* Initial release
