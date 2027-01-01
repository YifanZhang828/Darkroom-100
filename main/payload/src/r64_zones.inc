/* SPDX-License-Identifier: GPL-2.0-only */
/* Stable order in the menu and progress record. Append only. Zero is OFF.
 * Standard and summer imprints, minutes east of UTC, modern daylight rule.
 * Names at right are test identifiers for the independent IANA oracle. */
ZONE("GMT",     "GMT ALL YEAR",          "GMT","GMT",    0,FIXED)  /* Etc/GMT */
ZONE("BEIJING", "BEIJING CST",           "CST","CST",  480,FIXED)  /* Asia/Shanghai */
ZONE("HKG",     "HONG KONG HKT",         "HKT","HKT",  480,FIXED)  /* Asia/Hong_Kong */
ZONE("TAIPEI",  "TAIPEI CST",            "CST","CST",  480,FIXED)  /* Asia/Taipei */
ZONE("SINGAP.", "SINGAPORE SGT",         "SGT","SGT",  480,FIXED)  /* Asia/Singapore */
ZONE("TOKYO",   "TOKYO JST",             "JST","JST",  540,FIXED)  /* Asia/Tokyo */
ZONE("SEOUL",   "SEOUL KST",             "KST","KST",  540,FIXED)  /* Asia/Seoul */
ZONE("BANGKOK", "BANGKOK ICT",           "ICT","ICT",  420,FIXED)  /* Asia/Bangkok */
ZONE("DELHI",   "NEW DELHI IST",         "IST","IST",  330,FIXED)  /* Asia/Kolkata */
ZONE("NEPAL",   "KATHMANDU NPT",         "NPT","NPT",  345,FIXED)  /* Asia/Kathmandu */
ZONE("DUBAI",   "DUBAI GST",             "GST","GST",  240,FIXED)  /* Asia/Dubai */
ZONE("LONDON",  "LONDON GMT / BST",      "GMT","BST",    0,EUROPE) /* Europe/London */
ZONE("PARIS",   "PARIS CET / CEST",      "CET","CEST",  60,EUROPE) /* Europe/Paris */
ZONE("BERLIN",  "BERLIN CET / CEST",     "CET","CEST",  60,EUROPE) /* Europe/Berlin */
ZONE("ROME",    "ROME CET / CEST",       "CET","CEST",  60,EUROPE) /* Europe/Rome */
ZONE("MADRID",  "MADRID CET / CEST",     "CET","CEST",  60,EUROPE) /* Europe/Madrid */
ZONE("ATHENS",  "ATHENS EET / EEST",     "EET","EEST", 120,EUROPE) /* Europe/Athens */
ZONE("NYC",     "NEW YORK EST / EDT",    "EST","EDT", -300,AMERICA) /* America/New_York */
ZONE("TORONTO", "TORONTO EST / EDT",     "EST","EDT", -300,AMERICA) /* America/Toronto */
ZONE("CHICAGO", "CHICAGO CST / CDT",     "CST","CDT", -360,AMERICA) /* America/Chicago */
ZONE("DENVER",  "DENVER MST / MDT",      "MST","MDT", -420,AMERICA) /* America/Denver */
ZONE("L.A.",    "LOS ANGELES PST / PDT", "PST","PDT", -480,AMERICA) /* America/Los_Angeles */
ZONE("PHOENIX", "PHOENIX MST",           "MST","MST", -420,FIXED)   /* America/Phoenix */
ZONE("ALASKA",  "ANCHORAGE AKST / AKDT", "AKST","AKDT",-540,AMERICA) /* America/Anchorage */
ZONE("HAWAII",  "HONOLULU HST",          "HST","HST", -600,FIXED)  /* Pacific/Honolulu */
ZONE("SYDNEY",  "SYDNEY AEST / AEDT",    "AEST","AEDT",600,AUS)    /* Australia/Sydney */
ZONE("NZ",      "AUCKLAND NZST / NZDT",  "NZST","NZDT",720,NZ)     /* Pacific/Auckland */
