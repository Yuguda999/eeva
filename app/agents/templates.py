"""
Business Type Templates — comprehensive catalog of supported business types.

The agent uses these templates as intelligent guidance for business classification,
onboarding, and context-aware interactions. Templates are data (not DB rows) so
they're easily extensible without migrations.

The AI is NOT limited to these — it can create custom types for novel businesses.
"""

# ─── Business Type Templates ────────────────────────────────────────────────

BUSINESS_TEMPLATES: dict[str, dict] = {
    # ── Retail & E-Commerce ──────────────────────────────────────────────
    "retail_fashion": {
        "display_name": "Fashion & Clothing",
        "description": "Clothing, accessories, shoes, bags, and fashion items",
        "suggested_categories": [
            "Women's Fashion", "Men's Fashion", "Children's Wear",
            "Accessories", "Footwear", "Bags & Purses", "Jewelry",
            "Traditional Wear", "Ankara & African Print",
        ],
        "catalog_label": "Products",
        "features": ["products", "inventory", "variants", "delivery"],
        "onboarding_hints": [
            "What kind of fashion do you sell?",
            "Do your items come in different sizes or colors?",
        ],
    },
    "retail_electronics": {
        "display_name": "Electronics & Gadgets",
        "description": "Phones, laptops, accessories, and electronic devices",
        "suggested_categories": [
            "Phones", "Laptops", "Tablets", "Audio & Headphones",
            "Phone Accessories", "Chargers & Cables", "Gaming",
            "Smart Home", "Computer Parts",
        ],
        "catalog_label": "Products",
        "features": ["products", "inventory", "variants", "warranty"],
        "onboarding_hints": [
            "What electronics do you sell?",
            "Do you offer warranties?",
        ],
    },
    "retail_beauty": {
        "display_name": "Beauty & Cosmetics",
        "description": "Skincare, makeup, hair products, and beauty supplies",
        "suggested_categories": [
            "Skincare", "Makeup", "Hair Care", "Fragrances",
            "Nail Care", "Body Care", "Men's Grooming",
            "Organic & Natural", "Beauty Tools",
        ],
        "catalog_label": "Products",
        "features": ["products", "inventory"],
        "onboarding_hints": [
            "What beauty products do you sell?",
            "Are they handmade or branded?",
        ],
    },
    "retail_general": {
        "display_name": "General Retail / Shop",
        "description": "General merchandise, supermarket, convenience store",
        "suggested_categories": [
            "Household", "Groceries", "Stationery", "Gifts",
            "Toys", "Home Decor", "Kitchenware", "Tools",
        ],
        "catalog_label": "Products",
        "features": ["products", "inventory", "delivery"],
        "onboarding_hints": [
            "What do you sell in your shop?",
        ],
    },
    "retail_health": {
        "display_name": "Health & Pharmacy",
        "description": "Pharmaceuticals, supplements, health products",
        "suggested_categories": [
            "Medicines", "Supplements", "First Aid", "Baby Care",
            "Personal Hygiene", "Medical Devices", "Herbal Products",
        ],
        "catalog_label": "Products",
        "features": ["products", "inventory"],
        "onboarding_hints": [
            "What health products do you offer?",
        ],
    },

    # ── Food & Beverage ──────────────────────────────────────────────────
    "food_bakery": {
        "display_name": "Bakery & Pastries",
        "description": "Cakes, pastries, bread, and baked goods",
        "suggested_categories": [
            "Cakes", "Cupcakes", "Pastries", "Bread",
            "Cookies", "Pies & Tarts", "Custom Orders",
            "Wedding Cakes", "Birthday Cakes",
        ],
        "catalog_label": "Menu Items",
        "features": ["products", "booking", "delivery", "custom_orders"],
        "onboarding_hints": [
            "What do you bake?",
            "Do you take custom cake orders?",
        ],
    },
    "food_restaurant": {
        "display_name": "Restaurant & Food Service",
        "description": "Restaurants, food vendors, meal prep, catering",
        "suggested_categories": [
            "Main Dishes", "Soups & Stews", "Rice Dishes",
            "Grilled & BBQ", "Drinks", "Desserts",
            "Breakfast", "Lunch Specials", "Platters",
        ],
        "catalog_label": "Menu Items",
        "features": ["products", "delivery", "booking"],
        "onboarding_hints": [
            "What kind of food do you serve?",
            "Do you do delivery?",
        ],
    },
    "food_drinks": {
        "display_name": "Drinks & Beverages",
        "description": "Smoothies, cocktails, juices, coffee, drinks vendor",
        "suggested_categories": [
            "Smoothies", "Fresh Juices", "Coffee & Tea",
            "Cocktails", "Soft Drinks", "Energy Drinks",
            "Milkshakes", "Healthy Drinks",
        ],
        "catalog_label": "Menu Items",
        "features": ["products", "delivery"],
        "onboarding_hints": [
            "What drinks do you make?",
        ],
    },
    "food_catering": {
        "display_name": "Catering & Events",
        "description": "Event catering, party food, bulk meal preparation",
        "suggested_categories": [
            "Small Chops", "Full Catering", "Party Jollof",
            "Drinks Packages", "Event Platters", "Dessert Tables",
        ],
        "catalog_label": "Packages",
        "features": ["products", "booking", "custom_orders"],
        "onboarding_hints": [
            "What events do you cater for?",
            "What's your minimum order?",
        ],
    },

    # ── Services ─────────────────────────────────────────────────────────
    "service_salon": {
        "display_name": "Salon & Beauty Services",
        "description": "Hair salon, barbershop, nail studio, beauty services",
        "suggested_categories": [
            "Haircuts", "Hair Styling", "Braiding & Weaving",
            "Nails", "Facials", "Makeup", "Lashes & Brows",
            "Spa Treatments", "Men's Grooming",
        ],
        "catalog_label": "Services",
        "features": ["services", "booking", "membership"],
        "onboarding_hints": [
            "What beauty services do you offer?",
            "Do you work from a shop or visit clients?",
        ],
    },
    "service_cleaning": {
        "display_name": "Cleaning & Maintenance",
        "description": "Home cleaning, laundry, fumigation, maintenance",
        "suggested_categories": [
            "Home Cleaning", "Office Cleaning", "Laundry",
            "Dry Cleaning", "Fumigation", "Deep Cleaning",
            "Carpet Cleaning", "Window Cleaning",
        ],
        "catalog_label": "Services",
        "features": ["services", "booking"],
        "onboarding_hints": [
            "What cleaning services do you provide?",
            "Do you serve homes, offices, or both?",
        ],
    },
    "service_repair": {
        "display_name": "Repair & Technical Services",
        "description": "Phone repair, electronics repair, plumbing, electrical",
        "suggested_categories": [
            "Phone Repair", "Laptop Repair", "AC Servicing",
            "Plumbing", "Electrical", "Generator Repair",
            "Car Repair", "Appliance Repair",
        ],
        "catalog_label": "Services",
        "features": ["services", "booking"],
        "onboarding_hints": [
            "What do you repair or fix?",
        ],
    },
    "service_consulting": {
        "display_name": "Consulting & Professional Services",
        "description": "Business consulting, legal, accounting, coaching",
        "suggested_categories": [
            "Business Consulting", "Legal Services", "Accounting",
            "Tax Services", "HR & Recruitment", "Marketing",
            "Life Coaching", "Career Coaching",
        ],
        "catalog_label": "Services",
        "features": ["services", "booking", "membership"],
        "onboarding_hints": [
            "What kind of consulting do you offer?",
            "Do you offer packages or hourly rates?",
        ],
    },
    "service_tutoring": {
        "display_name": "Tutoring & Education",
        "description": "Private tutoring, lessons, coaching, training",
        "suggested_categories": [
            "Mathematics", "Sciences", "Languages", "Music Lessons",
            "Test Prep", "Programming", "Business Skills",
            "Arts & Crafts Classes", "Driving Lessons",
        ],
        "catalog_label": "Lessons",
        "features": ["services", "booking", "membership"],
        "onboarding_hints": [
            "What subjects or skills do you teach?",
            "Do you teach online, in-person, or both?",
        ],
    },
    "service_logistics": {
        "display_name": "Logistics & Delivery",
        "description": "Dispatch, delivery, courier, moving services",
        "suggested_categories": [
            "Same-Day Delivery", "Inter-State Delivery",
            "Document Dispatch", "Moving Services",
            "Cargo", "Express Delivery",
        ],
        "catalog_label": "Services",
        "features": ["services", "booking"],
        "onboarding_hints": [
            "What delivery area do you cover?",
        ],
    },

    # ── Creative & Art ───────────────────────────────────────────────────
    "creative_art": {
        "display_name": "Art & Gallery",
        "description": "Paintings, sculptures, art prints, gallery",
        "suggested_categories": [
            "Paintings", "Drawings", "Sculptures", "Art Prints",
            "Digital Art", "Mixed Media", "Photography Prints",
            "Custom Portraits", "Wall Art",
        ],
        "catalog_label": "Artworks",
        "features": ["products", "custom_orders"],
        "onboarding_hints": [
            "What kind of art do you create?",
            "Do you take custom commissions?",
        ],
    },
    "creative_crafts": {
        "display_name": "Crafts & Handmade",
        "description": "Handmade crafts, beadwork, woodwork, pottery, DIY",
        "suggested_categories": [
            "Beadwork & Jewelry", "Woodwork", "Pottery & Ceramics",
            "Leather Craft", "Sewing & Embroidery", "Candles & Soap",
            "Knitting & Crochet", "Paper Crafts", "Custom Gifts",
        ],
        "catalog_label": "Creations",
        "features": ["products", "custom_orders"],
        "onboarding_hints": [
            "What do you make by hand?",
            "Do you do custom orders?",
        ],
    },
    "creative_photography": {
        "display_name": "Photography & Videography",
        "description": "Event photography, portraits, video production",
        "suggested_categories": [
            "Wedding Photography", "Portrait Sessions", "Event Coverage",
            "Product Photography", "Video Production", "Drone",
            "Photo Editing", "Album & Prints",
        ],
        "catalog_label": "Packages",
        "features": ["services", "booking", "custom_orders"],
        "onboarding_hints": [
            "What kind of photography do you do?",
            "Do you offer packages?",
        ],
    },
    "creative_music": {
        "display_name": "Music & Entertainment",
        "description": "Music production, DJ services, live performances, beats",
        "suggested_categories": [
            "Beat Production", "Mixing & Mastering", "DJ Services",
            "Live Performance", "Music Lessons", "Jingles",
            "Voice Over", "Sound Engineering",
        ],
        "catalog_label": "Services",
        "features": ["services", "booking", "products"],
        "onboarding_hints": [
            "What music services do you offer?",
        ],
    },

    # ── Memberships & Subscriptions ──────────────────────────────────────
    "membership_fitness": {
        "display_name": "Fitness & Gym",
        "description": "Gym, fitness studio, personal training, yoga",
        "suggested_categories": [
            "Monthly Membership", "Personal Training", "Group Classes",
            "Yoga", "Pilates", "CrossFit", "Swimming",
            "Martial Arts", "Dance Fitness",
        ],
        "catalog_label": "Plans",
        "features": ["membership", "booking", "services"],
        "onboarding_hints": [
            "What fitness services do you offer?",
            "Do you have membership plans?",
        ],
    },
    "membership_club": {
        "display_name": "Club & Community",
        "description": "Social clubs, communities, co-working spaces",
        "suggested_categories": [
            "Standard Membership", "Premium Membership", "VIP",
            "Day Pass", "Student", "Corporate",
            "Event Access", "Co-working",
        ],
        "catalog_label": "Memberships",
        "features": ["membership"],
        "onboarding_hints": [
            "What kind of club or community is this?",
            "What are the membership tiers?",
        ],
    },
    "membership_subscription": {
        "display_name": "Subscription Box / Service",
        "description": "Recurring deliveries, subscription boxes, curated packages",
        "suggested_categories": [
            "Monthly Box", "Quarterly Box", "Weekly Delivery",
            "Premium Subscription", "Basic Subscription",
            "Gift Subscription",
        ],
        "catalog_label": "Subscriptions",
        "features": ["membership", "products", "delivery"],
        "onboarding_hints": [
            "What do your subscribers receive?",
            "How often do you deliver?",
        ],
    },

    # ── Digital & Tech ───────────────────────────────────────────────────
    "digital_products": {
        "display_name": "Digital Products",
        "description": "E-books, templates, presets, digital downloads",
        "suggested_categories": [
            "E-books", "Templates", "Presets & Filters",
            "Digital Art", "Printables", "Software",
            "Courses", "Audio Files",
        ],
        "catalog_label": "Products",
        "features": ["products"],
        "onboarding_hints": [
            "What digital products do you sell?",
        ],
    },
    "digital_courses": {
        "display_name": "Online Courses & Training",
        "description": "Online courses, webinars, workshops, coaching programs",
        "suggested_categories": [
            "Self-Paced Courses", "Live Workshops", "Webinars",
            "Masterclasses", "Bootcamps", "Certification Programs",
            "Mentorship", "Group Coaching",
        ],
        "catalog_label": "Courses",
        "features": ["products", "membership", "booking"],
        "onboarding_hints": [
            "What do you teach online?",
            "Are your courses live or self-paced?",
        ],
    },

    # ── Agriculture ──────────────────────────────────────────────────────
    "agriculture": {
        "display_name": "Agriculture & Farm Produce",
        "description": "Farm produce, livestock, agricultural supplies",
        "suggested_categories": [
            "Fresh Produce", "Grains & Cereals", "Poultry",
            "Fish & Seafood", "Livestock", "Seeds & Seedlings",
            "Farm Equipment", "Organic Produce", "Processed Foods",
        ],
        "catalog_label": "Products",
        "features": ["products", "delivery", "inventory"],
        "onboarding_hints": [
            "What do you farm or sell?",
            "Do you sell wholesale or retail?",
        ],
    },

    # ── Events ───────────────────────────────────────────────────────────
    "events": {
        "display_name": "Events & Entertainment",
        "description": "Event planning, decorations, rentals, entertainment",
        "suggested_categories": [
            "Event Planning", "Decorations", "Equipment Rental",
            "MC & Hosting", "Venue Booking", "Sound & Lighting",
            "Photo Booth", "Party Supplies",
        ],
        "catalog_label": "Services",
        "features": ["services", "booking", "products"],
        "onboarding_hints": [
            "What events do you handle?",
            "Do you offer full planning or specific services?",
        ],
    },

    # ── Real Estate ──────────────────────────────────────────────────────
    "real_estate": {
        "display_name": "Real Estate & Property",
        "description": "Property sales, rentals, short-lets, real estate agency",
        "suggested_categories": [
            "For Sale", "For Rent", "Short-Let", "Land",
            "Commercial Property", "Residential",
            "Property Management", "Inspection",
        ],
        "catalog_label": "Listings",
        "features": ["products", "booking"],
        "onboarding_hints": [
            "Do you sell, rent, or manage properties?",
            "What area do you cover?",
        ],
    },

    # ── Freelance & Professional ─────────────────────────────────────────
    "freelance_creative": {
        "display_name": "Freelance Creative",
        "description": "Graphic design, web development, writing, content creation",
        "suggested_categories": [
            "Logo Design", "Flyer Design", "Web Design",
            "Social Media Management", "Content Writing",
            "Video Editing", "UI/UX Design", "Branding",
        ],
        "catalog_label": "Services",
        "features": ["services", "booking", "products"],
        "onboarding_hints": [
            "What creative services do you offer?",
            "Do you have service packages?",
        ],
    },

    # ── Automotive ───────────────────────────────────────────────────────
    "automotive_sales": {
        "display_name": "Car Sales & Dealership",
        "description": "New and used cars, motorcycles, vehicle dealership",
        "suggested_categories": [
            "Sedans", "SUVs", "Trucks", "Motorcycles",
            "Commercial Vehicles", "Spare Parts", "Used Cars",
            "Luxury Vehicles", "Electric Vehicles",
        ],
        "catalog_label": "Vehicles",
        "features": ["products", "inventory"],
        "onboarding_hints": [
            "Do you sell new or used vehicles?",
            "What brands do you carry?",
        ],
    },
    "automotive_service": {
        "display_name": "Auto Workshop & Services",
        "description": "Car wash, mechanic, auto detailing, panel beating, towing",
        "suggested_categories": [
            "Car Wash", "Full Detailing", "Oil Change",
            "Brake Service", "Panel Beating", "Spray Painting",
            "Diagnostics", "Towing", "Tyre Services",
        ],
        "catalog_label": "Services",
        "features": ["services", "booking"],
        "onboarding_hints": [
            "What auto services do you provide?",
            "Do customers book appointments?",
        ],
    },
    "automotive_parts": {
        "display_name": "Auto Parts & Accessories",
        "description": "Car parts, accessories, tyres, batteries, vehicle add-ons",
        "suggested_categories": [
            "Engine Parts", "Tyres", "Batteries", "Car Accessories",
            "Filters & Oils", "Body Parts", "Lighting",
            "Audio & Electronics", "Interior Accessories",
        ],
        "catalog_label": "Products",
        "features": ["products", "inventory", "delivery"],
        "onboarding_hints": [
            "What vehicle parts do you sell?",
        ],
    },

    # ── Pets ─────────────────────────────────────────────────────────────
    "pets_shop": {
        "display_name": "Pet Shop & Supplies",
        "description": "Pet food, accessories, live animals, aquariums",
        "suggested_categories": [
            "Dog Food", "Cat Food", "Pet Accessories", "Aquarium",
            "Live Pets", "Pet Grooming Supplies", "Pet Toys",
            "Cages & Enclosures", "Pet Health",
        ],
        "catalog_label": "Products",
        "features": ["products", "inventory", "delivery"],
        "onboarding_hints": [
            "What pets or pet products do you sell?",
        ],
    },
    "pets_services": {
        "display_name": "Pet Services",
        "description": "Pet grooming, veterinary, pet boarding, dog walking, training",
        "suggested_categories": [
            "Pet Grooming", "Veterinary Care", "Pet Boarding",
            "Dog Walking", "Pet Training", "Pet Sitting",
            "Pet Transport", "Pet Photography",
        ],
        "catalog_label": "Services",
        "features": ["services", "booking"],
        "onboarding_hints": [
            "What pet services do you offer?",
        ],
    },

    # ── Fashion Design & Tailoring ───────────────────────────────────────
    "tailoring": {
        "display_name": "Tailoring & Fashion Design",
        "description": "Custom clothing, bespoke tailoring, fashion design, alterations",
        "suggested_categories": [
            "Custom Suits", "Traditional Wear", "Wedding Dresses",
            "Ankara Styles", "Alterations", "Uniforms",
            "Corporate Wear", "Children's Clothing", "Agbada & Kaftan",
        ],
        "catalog_label": "Designs",
        "features": ["services", "booking", "products", "custom_orders"],
        "onboarding_hints": [
            "What do you sew or design?",
            "Do you take custom measurements?",
        ],
    },

    # ── Printing & Branding ──────────────────────────────────────────────
    "printing": {
        "display_name": "Printing & Branding",
        "description": "Business cards, banners, merchandise, custom printing, souvenirs",
        "suggested_categories": [
            "Business Cards", "Banners & Flex", "Branded Merchandise",
            "T-Shirt Printing", "Mugs & Gifts", "Stickers & Labels",
            "Calendars", "Invitations", "Souvenirs",
        ],
        "catalog_label": "Products",
        "features": ["products", "custom_orders"],
        "onboarding_hints": [
            "What printing services do you offer?",
            "Do you handle bulk orders?",
        ],
    },

    # ── Construction & Building ──────────────────────────────────────────
    "construction": {
        "display_name": "Construction & Building",
        "description": "Building construction, renovation, architecture, building materials",
        "suggested_categories": [
            "Residential Building", "Commercial Building",
            "Renovation", "Interior Finishing", "Roofing",
            "Tiling & Flooring", "Building Materials",
            "Architectural Design", "Project Management",
        ],
        "catalog_label": "Services",
        "features": ["services", "products", "booking"],
        "onboarding_hints": [
            "What construction services do you offer?",
            "Do you supply materials too?",
        ],
    },

    # ── Childcare & Education ────────────────────────────────────────────
    "childcare": {
        "display_name": "Childcare & Nursery",
        "description": "Daycare, crèche, after-school care, nanny services",
        "suggested_categories": [
            "Full-Day Care", "Half-Day Care", "After-School Program",
            "Holiday Camp", "Baby Sitting", "Nanny Service",
            "Montessori", "Play Group",
        ],
        "catalog_label": "Programs",
        "features": ["services", "membership", "booking"],
        "onboarding_hints": [
            "What age groups do you serve?",
            "What programs do you offer?",
        ],
    },

    # ── Wedding & Bridal ─────────────────────────────────────────────────
    "wedding": {
        "display_name": "Wedding & Bridal Services",
        "description": "Wedding planning, bridal services, aso ebi, wedding décor",
        "suggested_categories": [
            "Full Wedding Planning", "Bridal Makeup", "Bridal Hair",
            "Aso Ebi", "Wedding Décor", "Wedding Cake",
            "Bridal Shower", "Wedding Photography", "MC & Entertainment",
        ],
        "catalog_label": "Packages",
        "features": ["services", "booking", "products", "custom_orders"],
        "onboarding_hints": [
            "What wedding services do you offer?",
            "Do you do full planning or specific services?",
        ],
    },

    # ── Thrift & Vintage ─────────────────────────────────────────────────
    "thrift": {
        "display_name": "Thrift & Vintage",
        "description": "Second-hand items, vintage clothing, okrika, fairly-used goods",
        "suggested_categories": [
            "Thrift Clothing", "Vintage Fashion", "Used Electronics",
            "Used Furniture", "Bale Selection", "Grade A Picks",
            "Shoes & Bags", "Accessories", "Home Items",
        ],
        "catalog_label": "Items",
        "features": ["products", "inventory", "delivery"],
        "onboarding_hints": [
            "What kind of thrift items do you sell?",
            "Where do you source your items?",
        ],
    },

    # ── Wholesale & Distribution ─────────────────────────────────────────
    "wholesale": {
        "display_name": "Wholesale & Distribution",
        "description": "Bulk goods, wholesale supply, distribution, trade",
        "suggested_categories": [
            "FMCG", "Beverages", "Raw Materials",
            "Electronics Wholesale", "Textiles", "Building Materials",
            "Agricultural Produce", "Industrial Supplies",
        ],
        "catalog_label": "Products",
        "features": ["products", "inventory", "delivery"],
        "onboarding_hints": [
            "What do you supply in bulk?",
            "What's your minimum order?",
        ],
    },

    # ── Financial Services ───────────────────────────────────────────────
    "financial_services": {
        "display_name": "Financial Services",
        "description": "Insurance, forex, money transfer, POS, microfinance, savings",
        "suggested_categories": [
            "Insurance", "Forex & Bureau de Change", "Money Transfer",
            "POS Services", "Microfinance", "Savings & Investment",
            "Tax Filing", "Pension", "Credit & Loans",
        ],
        "catalog_label": "Services",
        "features": ["services", "products"],
        "onboarding_hints": [
            "What financial services do you provide?",
        ],
    },

    # ── Travel & Tourism ─────────────────────────────────────────────────
    "travel": {
        "display_name": "Travel & Tourism",
        "description": "Travel agency, tours, visa processing, flight booking",
        "suggested_categories": [
            "Flight Booking", "Hotel Reservation", "Visa Processing",
            "Tour Packages", "Travel Insurance", "Airport Transfers",
            "Car Hire", "Cruise Packages", "Hajj & Umrah",
        ],
        "catalog_label": "Packages",
        "features": ["services", "booking", "products"],
        "onboarding_hints": [
            "What travel services do you offer?",
            "Do you handle visa processing?",
        ],
    },

    # ── Accommodation ────────────────────────────────────────────────────
    "accommodation": {
        "display_name": "Hotels & Accommodation",
        "description": "Hotels, guest houses, Airbnb, short-let apartments, hostels",
        "suggested_categories": [
            "Standard Room", "Deluxe Room", "Suite",
            "Short-Let Apartment", "Guest House", "Hostel",
            "Event Space", "Conference Room",
        ],
        "catalog_label": "Rooms",
        "features": ["products", "booking", "membership"],
        "onboarding_hints": [
            "What type of accommodation do you offer?",
            "How many rooms/units?",
        ],
    },

    # ── Sports & Academy ─────────────────────────────────────────────────
    "sports_academy": {
        "display_name": "Sports & Academy",
        "description": "Football academy, swimming lessons, sports coaching, martial arts",
        "suggested_categories": [
            "Football", "Swimming", "Basketball", "Tennis",
            "Martial Arts", "Dance", "Athletics",
            "Personal Coaching", "Group Training",
        ],
        "catalog_label": "Programs",
        "features": ["services", "booking", "membership"],
        "onboarding_hints": [
            "What sport or activity do you teach?",
            "Do you have age groups or levels?",
        ],
    },

    # ── Car Rental & Vehicle Hire ────────────────────────────────────────
    "car_rental": {
        "display_name": "Car Rental & Vehicle Hire",
        "description": "Car rental, vehicle hire, bus charter, equipment rental",
        "suggested_categories": [
            "Economy Cars", "SUVs", "Luxury Vehicles",
            "Buses & Vans", "Motorcycles", "With Driver",
            "Self-Drive", "Airport Pickup", "Equipment Rental",
        ],
        "catalog_label": "Vehicles",
        "features": ["products", "booking"],
        "onboarding_hints": [
            "What vehicles do you rent out?",
            "Do you offer drivers?",
        ],
    },

    # ── Interior Design & Home Services ──────────────────────────────────
    "interior_design": {
        "display_name": "Interior Design & Décor",
        "description": "Interior design, home décor, furniture, curtains, wallpaper",
        "suggested_categories": [
            "Living Room Design", "Bedroom Design", "Office Design",
            "Curtains & Blinds", "Wallpaper", "Furniture",
            "Lighting", "Custom Décor", "Kitchen Design",
        ],
        "catalog_label": "Services",
        "features": ["services", "products", "booking", "custom_orders"],
        "onboarding_hints": [
            "What interior services do you offer?",
            "Do you sell décor products too?",
        ],
    },

    # ── Laundry & Dry Cleaning ───────────────────────────────────────────
    "laundry": {
        "display_name": "Laundry & Dry Cleaning",
        "description": "Laundry service, dry cleaning, ironing, shoe cleaning",
        "suggested_categories": [
            "Wash & Fold", "Dry Cleaning", "Ironing Only",
            "Shoe Cleaning", "Curtain Cleaning", "Duvet Cleaning",
            "Express Service", "Pickup & Delivery",
        ],
        "catalog_label": "Services",
        "features": ["services", "booking", "delivery"],
        "onboarding_hints": [
            "What laundry services do you offer?",
            "Do you pick up and deliver?",
        ],
    },

    # ── Security Services ────────────────────────────────────────────────
    "security": {
        "display_name": "Security Services",
        "description": "Security guards, CCTV installation, alarm systems, bodyguards",
        "suggested_categories": [
            "Security Guards", "CCTV Installation", "Alarm Systems",
            "Access Control", "Fire Safety", "Bodyguard Services",
            "Event Security", "Patrol Services",
        ],
        "catalog_label": "Services",
        "features": ["services", "products", "booking"],
        "onboarding_hints": [
            "What security services do you provide?",
        ],
    },

    # ── Waste & Recycling ────────────────────────────────────────────────
    "waste_recycling": {
        "display_name": "Waste Management & Recycling",
        "description": "Waste collection, recycling, scrap buying, environmental services",
        "suggested_categories": [
            "Waste Collection", "Recycling", "Scrap Metal",
            "Plastic Recycling", "E-Waste", "Composting",
            "Industrial Waste", "Drainage Cleaning",
        ],
        "catalog_label": "Services",
        "features": ["services", "booking"],
        "onboarding_hints": [
            "What waste services do you offer?",
        ],
    },

    # ── Media & Publishing ───────────────────────────────────────────────
    "media_publishing": {
        "display_name": "Media & Publishing",
        "description": "Blog, magazine, news, podcast, content platform, publishing house",
        "suggested_categories": [
            "News & Articles", "Podcast", "Magazine",
            "Book Publishing", "Advertising", "PR Services",
            "Newsletter", "Sponsored Content",
        ],
        "catalog_label": "Content",
        "features": ["products", "membership", "services"],
        "onboarding_hints": [
            "What kind of media do you produce?",
            "Do you have a subscription model?",
        ],
    },

    # ── Import & Export / Trading ─────────────────────────────────────────
    "import_export": {
        "display_name": "Import & Export / Trading",
        "description": "Importing goods, exporting products, international trade, clearing agent",
        "suggested_categories": [
            "Electronics Import", "Clothing Import", "Car Import",
            "Food Export", "Raw Materials", "Clearing & Forwarding",
            "Customs Brokerage", "Shipping & Freight",
        ],
        "catalog_label": "Products",
        "features": ["products", "delivery", "inventory"],
        "onboarding_hints": [
            "What do you import or export?",
            "What countries do you trade with?",
        ],
    },

    # ── Personal Care & Spa ──────────────────────────────────────────────
    "spa_wellness": {
        "display_name": "Spa & Wellness",
        "description": "Day spa, massage, sauna, relaxation therapy, wellness center",
        "suggested_categories": [
            "Full Body Massage", "Facial Treatment", "Sauna & Steam",
            "Manicure & Pedicure", "Body Scrub", "Aromatherapy",
            "Couples Package", "VIP Treatment", "Reflexology",
        ],
        "catalog_label": "Treatments",
        "features": ["services", "booking", "membership", "products"],
        "onboarding_hints": [
            "What spa treatments do you offer?",
            "Do you have membership packages?",
        ],
    },

    # ── Catch-All ────────────────────────────────────────────────────────
    "custom": {
        "display_name": "Custom / Other",
        "description": "A unique business that doesn't fit standard categories",
        "suggested_categories": [],
        "catalog_label": "Items",
        "features": ["products", "services", "booking"],
        "onboarding_hints": [
            "Tell me more about what you do!",
        ],
    },
}


# ─── Helper Functions ────────────────────────────────────────────────────────

def get_template(type_key: str) -> dict | None:
    """Get a specific template by its type key."""
    return BUSINESS_TEMPLATES.get(type_key)


def get_all_type_keys() -> list[str]:
    """Get all available business type keys."""
    return list(BUSINESS_TEMPLATES.keys())


def get_template_summary() -> str:
    """Get a concise summary of all templates for the agent to use.

    Returns a formatted string the agent can present to users or use
    for business type classification.
    """
    lines = []
    for key, tmpl in BUSINESS_TEMPLATES.items():
        if key == "custom":
            continue
        lines.append(f"• {tmpl['display_name']} ({key}): {tmpl['description']}")
    lines.append(f"• Custom / Other (custom): For unique businesses not listed above")
    return "\n".join(lines)


def get_catalog_label(type_key: str) -> str:
    """Get the catalog label for a business type (e.g., 'Products', 'Services', 'Menu Items')."""
    tmpl = BUSINESS_TEMPLATES.get(type_key)
    if tmpl:
        return tmpl.get("catalog_label", "Items")
    return "Items"


def has_feature(type_key: str, feature: str) -> bool:
    """Check if a business type supports a specific feature."""
    tmpl = BUSINESS_TEMPLATES.get(type_key)
    if tmpl:
        return feature in tmpl.get("features", [])
    return False
