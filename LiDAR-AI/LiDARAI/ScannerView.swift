import SwiftUI
import RealityKit

struct ARSurface: UIViewRepresentable {
    let manager:ARMeshManager
    func makeUIView(context:Context)->ARView {let v=ARView(frame:.zero,cameraMode:.ar,automaticallyConfigureSession:false);manager.attach(v);return v}
    func updateUIView(_ uiView:ARView,context:Context){}
}
struct ScannerView: View {
    @ObservedObject var manager:ARMeshManager
    let onFinish:(PassoCapture)->Void
    @State private var showSettings=false
    @State private var confirmReplace=false
    var body:some View {
        ZStack {
            if manager.supported { ARSurface(manager:manager).ignoresSafeArea() } else {Color.black.ignoresSafeArea()}
            if manager.hasBox && manager.showOverlay {
                Canvas { context,size in
                    var halo=Path(), dots=Path()
                    for p in manager.screenDots {
                        let x=p.x*size.width,y=p.y*size.height
                        halo.addEllipse(in:CGRect(x:x-3.4,y:y-3.4,width:6.8,height:6.8))
                        dots.addEllipse(in:CGRect(x:x-2.1,y:y-2.1,width:4.2,height:4.2))
                    }
                    context.fill(halo,with:.color(.black.opacity(0.72)))
                    context.fill(dots,with:.color(Color(red:0.45,green:1,blue:0.42).opacity(0.92)))
                }.ignoresSafeArea().allowsHitTesting(false).accessibilityHidden(true)
            }
            if manager.running {
                ZStack {
                    if !manager.hasBox {
                        GeometryReader { g in
                            let w=g.size.width,h=g.size.height,l=min(w,h)*0.17
                            Path { p in
                                p.move(to:CGPoint(x:0,y:l));p.addLine(to:CGPoint(x:0,y:0));p.addLine(to:CGPoint(x:l,y:0))
                                p.move(to:CGPoint(x:w-l,y:0));p.addLine(to:CGPoint(x:w,y:0));p.addLine(to:CGPoint(x:w,y:l))
                                p.move(to:CGPoint(x:0,y:h-l));p.addLine(to:CGPoint(x:0,y:h));p.addLine(to:CGPoint(x:l,y:h))
                                p.move(to:CGPoint(x:w-l,y:h));p.addLine(to:CGPoint(x:w,y:h));p.addLine(to:CGPoint(x:w,y:h-l))
                            }.stroke(.white,style:StrokeStyle(lineWidth:3,lineCap:.round,lineJoin:.round)).padding(2)
                        }.frame(width:210,height:245)
                    }
                    Image(systemName:"plus").font(.title.weight(.thin)).foregroundStyle(.cyan)
                }.allowsHitTesting(false)
            }
            VStack(spacing:10) {
                VStack(alignment:.leading,spacing:9) {
                    HStack {
                        Label("Scan 3D",systemImage:"viewfinder").font(.headline)
                        Spacer()
                        Text(manager.tracking).font(.caption).foregroundStyle(manager.running ? .green:.secondary)
                        Button{showSettings=true}label:{Image(systemName:"slider.horizontal.3").font(.title3)}.buttonStyle(.plain)
                    }
                    if manager.hasBox {
                        HStack {
                            Label("\(manager.sectors.filter{$0}.count)/24 ракурсов",systemImage:"circle.dotted")
                            Spacer()
                            Text(manager.depthDistance.map{String(format:"%.0f см",Double($0)*100)} ?? "— см")
                        }.font(.caption.monospacedDigit())
                        ProgressView(value:Double(manager.coverage),total:100).tint(.green)
                        if manager.mode == .object {
                            HStack(spacing:4) {
                                Text("Сбоку").font(.caption2).fixedSize()
                                tinyRow(0)
                                Text("Сверху").font(.caption2).fixedSize()
                                tinyRow(12)
                            }
                        }
                    }
                    if let h=manager.relativeHeightCM { Text("Высота камеры от центра зоны: \(h) см").font(.caption2) }
                    if manager.motionWarning {Label("Медленнее",systemImage:"hand.raised").font(.caption).foregroundStyle(.orange)}
                    if manager.hasBox && manager.showOverlay {
                        Text(manager.screenDots.isEmpty ? "Здесь пока не видно снятых точек" : "Зелёные точки: уже снятая поверхность")
                            .font(.caption2).foregroundStyle(.secondary)
                    }
                }.padding(14).background(.ultraThinMaterial,in:RoundedRectangle(cornerRadius:20))
                Spacer()
                if !manager.supported {Text("Нужен iPhone / iPad с LiDAR.").padding().background(.regularMaterial,in:RoundedRectangle(cornerRadius:12))}
                if let error=manager.error {Text(error).font(.footnote).padding(10).background(.regularMaterial,in:RoundedRectangle(cornerRadius:12))}
                VStack(spacing:10) {
                    Text(manager.hint).font(.footnote).multilineTextAlignment(.center).frame(maxWidth:.infinity)
                    if manager.hasBox {
                        HStack {
                            Label("Захвачено: \(manager.captureFrames) кадров",systemImage:"checkmark.circle").font(.caption)
                            Spacer()
                            Button {manager.showOverlay.toggle()} label:{Image(systemName:manager.showOverlay ? "eye":"eye.slash")}.buttonStyle(.borderless)
                        }
                        Button {manager.captureFeature()} label: {
                            Label(manager.photoBusy ? "Сохранение кадра…" : "Фото крепления · \(manager.features.count)/6",systemImage:"camera.viewfinder").frame(maxWidth:.infinity)
                        }.buttonStyle(.bordered).disabled(!manager.running || manager.motionWarning || manager.photoBusy || manager.features.count>=6)
                    } else {
                        Picker("Режим",selection:$manager.mode) {
                            Text("Предмет").tag(PassoScanMode.object)
                            Text("Поверхность").tag(PassoScanMode.overview)
                            Text("Детали").tag(PassoScanMode.detail)
                        }.pickerStyle(.segmented).onChange(of:manager.mode){ mode in
                            manager.boxSize=mode == .overview ? 1.2 : 0.35
                            manager.clearTable()
                        }
                        if manager.mode == .object {
                            Text("Наведи рамку на предмет. Габариты вручную не нужны.").font(.caption)
                            HStack {
                                Button(manager.tableY == nil ? "Отметить опору" : "Сбросить опору") {
                                    if manager.tableY == nil { manager.markObjectSupport() } else { manager.clearTable() }
                                }.font(.caption).disabled(!manager.running)
                                Spacer()
                                Toggle("Автофото",isOn:$manager.autoPhotos).font(.caption).fixedSize()
                            }
                        } else {
                            Picker("Зона",selection:$manager.part) {
                                ForEach(["Передний бампер","Левый порог","Правый порог","Задний бампер","Другая деталь"],id:\.self){Text($0)}
                            }.font(.subheadline)
                            HStack {Text("Размер рамки");Spacer();Text(String(format:"%.0f см",manager.boxSize*100)).monospacedDigit()}.font(.caption)
                            Slider(value:$manager.boxSize,in:(manager.detail ? 0.15...0.85 : 0.55...2.40),step:0.05).tint(.cyan)
                        }
                    }
                    if !manager.hasBox {
                        Button{
                            if !manager.running {manager.start()}
                            else {manager.setBox()}
                        }label:{
                            let title = !manager.running ? "Запустить камеру" : "Сканировать"
                            Label(title,systemImage:"viewfinder").frame(maxWidth:.infinity).padding(.vertical,5)
                        }.buttonStyle(.borderedProminent).tint(.teal)
                    } else {
                        HStack {
                            Button{if manager.running{manager.pause()}else{manager.start()}}label:{Label(manager.running ? "Пауза":"Продолжить",systemImage:manager.running ? "pause.fill":"play.fill").frame(maxWidth:.infinity)}.buttonStyle(.bordered)
                            Button{confirmReplace=true}label:{Label("Заново",systemImage:"arrow.counterclockwise").frame(maxWidth:.infinity)}.buttonStyle(.bordered)
                        }
                        Button{if let m=manager.finish(){onFinish(m)}}label:{Label("Завершить скан",systemImage:"checkmark.circle.fill").frame(maxWidth:.infinity).padding(.vertical,5)}.buttonStyle(.borderedProminent).tint(.teal).disabled(manager.faceCount==0 || manager.photoBusy)
                    }
                }.padding(14).background(.regularMaterial,in:RoundedRectangle(cornerRadius:20)).disabled(!manager.supported)
            }.padding()
        }
        .alert("Удалить текущий скан?",isPresented:$confirmReplace) {Button("Отмена",role:.cancel){};Button("Начать заново",role:.destructive){manager.reset()}} message:{Text("Накопленная сетка будет удалена.")}
        .sheet(isPresented:$showSettings) {
            NavigationStack {
                Form {
                    Section("Выбор объекта") {
                        TextField("Подпись предмета (необязательно)",text:$manager.objectName)
                        Toggle("Автоматическая дистанция LiDAR",isOn:$manager.autoDepth)
                        if !manager.autoDepth {HStack {Text("Дистанция");Slider(value:$manager.distance,in:0.2...1.5,step:0.05);Text(String(format:"%.2f м",manager.distance))}}
                        HStack{Text("Сторона рамки");Slider(value:$manager.boxSize,in:(manager.detail ? 0.15...0.85 : 0.55...2.40),step:0.05);Text(String(format:"%.2f м",manager.boxSize))}
                        Text("Параметры области применяются при следующем выборе объекта.").font(.caption)
                    }.disabled(manager.hasBox)
                    Section("Отображение и фильтрация"){
                        Toggle("Показывать накопленную сетку",isOn:$manager.showOverlay)
                        Toggle("Исключать распознанные стены, пол и потолок",isOn:$manager.omitRoom).disabled(manager.hasBox)
                    }
                    Section("Как сканировать") {
                        Text("Для бампера пройдите слева направо и снимите нижнюю кромку под углом. Блестящий пластик снимайте при рассеянном свете. Для креплений используйте отдельный скан, наведите прицел на нужную точку и снимите фото с линейкой в плоскости детали. Проверьте сетку перед экспортом.")
                    }
                }.navigationTitle("Настройки сканера").toolbar{ToolbarItem(placement:.confirmationAction){Button("Готово"){showSettings=false}}}
            }
        }
    }
    private func tinyRow(_ offset:Int)->some View {
        HStack(spacing:2) {
            ForEach(0..<12,id:\.self){ i in
                RoundedRectangle(cornerRadius:2).fill(manager.sectors[i+offset] ? Color.green : .white.opacity(0.17)).frame(height:5)
            }
        }
    }
}
